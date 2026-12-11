"""Chunk documents, embed them, and persist vectors + metadata in SQLite."""
import json
import hashlib
import os
from pathlib import Path
import sqlite3
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

ROOT = Path(__file__).resolve().parent
DB = ROOT / "data" / "vectors.sqlite3"
DOCS = ROOT / "data" / "documents.json"
UPLOADS = ROOT / "data" / "uploaded_docs.json"
CHROMA_DIR = ROOT / "data" / "chroma"
COLLECTION = "mas_dr_research"
MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
MODEL_REVISION = "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"

def backend():
    # The inexpensive lexical backend exists only for isolated offline tests.
    return os.environ.get("MAS_CHAT_BACKEND", "dense")

def index_exists():
    if backend() == "tfidf":
        return DB.exists() and _index_digest(DB) == corpus_digest()
    if not CHROMA_DIR.exists():
        return False
    collections = _chroma_client().list_collections()
    return any(getattr(collection,"name",collection) == COLLECTION and
               (collection.metadata or {}).get("model_revision") == MODEL_REVISION and
               (collection.metadata or {}).get("corpus_digest") == corpus_digest()
               for collection in collections if hasattr(collection,"metadata"))

def documents():
    base=json.loads(DOCS.read_text(encoding="utf-8"))
    if UPLOADS.exists():base+=json.loads(UPLOADS.read_text(encoding="utf-8"))
    return base

def corpus_digest():
    data=json.dumps(documents(),ensure_ascii=False,sort_keys=True).encode("utf-8")
    return hashlib.sha256(data).hexdigest()

def _index_digest(path):
    try:
        with sqlite3.connect(path) as con:
            row=con.execute("SELECT value FROM meta WHERE key='corpus_digest'").fetchone()
        return row[0] if row else None
    except sqlite3.DatabaseError:return None

def _dense_model():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(MODEL_NAME, revision=MODEL_REVISION)

def _chroma_client():
    import chromadb
    return chromadb.PersistentClient(path=str(CHROMA_DIR))

def chunks():
    for doc in documents():
        for number, section in enumerate(doc["sections"], 1):
            yield {"id":f"{doc['id']}-{number:02d}","source":doc["source"],"title":doc["title"],"url":doc["url"],"version":doc["version"],"year":doc["year"],"status":doc["status"],"text":section}

def _embedder(texts):
    # Fixed local vectorizer, so the index can be rebuilt with no model download.
    return TfidfVectorizer(analyzer="char_wb",ngram_range=(2,4),sublinear_tf=True,norm="l2").fit(texts)

def _build_lexical_index():
    items = list(chunks())
    model = _embedder([c["text"] for c in items])
    matrix = model.transform([c["text"] for c in items]).toarray().astype("float32")
    DB.parent.mkdir(parents=True,exist_ok=True)
    with sqlite3.connect(DB) as con:
        con.execute("CREATE TABLE IF NOT EXISTS fragments (id TEXT PRIMARY KEY, source TEXT, title TEXT, url TEXT, version TEXT, year INTEGER, status TEXT, text TEXT, vector BLOB)")
        con.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
        con.execute("DELETE FROM fragments")
        con.executemany("INSERT INTO fragments VALUES (?,?,?,?,?,?,?,?,?)",[(c["id"],c["source"],c["title"],c["url"],c["version"],c["year"],c["status"],c["text"],matrix[i].tobytes()) for i,c in enumerate(items)])
        con.execute("INSERT OR REPLACE INTO meta VALUES (?,?)",("vocabulary",json.dumps(model.vocabulary_,ensure_ascii=False)))
        con.execute("INSERT OR REPLACE INTO meta VALUES (?,?)",("idf",json.dumps(model.idf_.tolist())))
        con.execute("INSERT OR REPLACE INTO meta VALUES (?,?)",("corpus_digest",corpus_digest()))
    return {"fragments":len(items),"db":str(DB)}

def build_index():
    if backend() == "tfidf":
        return _build_lexical_index()
    if backend() != "dense":
        raise ValueError("Unknown retrieval backend")
    items = list(chunks())
    vectors = _dense_model().encode(
        [item["text"] for item in items],
        normalize_embeddings=True, convert_to_numpy=True,
    ).tolist()
    client = _chroma_client()
    if any(getattr(collection,"name",collection) == COLLECTION for collection in client.list_collections()):
        client.delete_collection(COLLECTION)
    collection = client.create_collection(COLLECTION, metadata={
        "hnsw:space": "cosine", "model_name": MODEL_NAME,
        "model_revision": MODEL_REVISION, "corpus_digest": corpus_digest(),
    })
    collection.add(
        ids=[item["id"] for item in items],
        documents=[item["text"] for item in items],
        embeddings=vectors,
        metadatas=[{key:item[key] for key in ("source","title","url","version","year","status")} for item in items],
    )
    return {"fragments":len(items),"db":str(CHROMA_DIR),
            "model":MODEL_NAME,"revision":MODEL_REVISION}

def _search_lexical(query,top_k,min_similarity):
    if not index_exists(): build_index()
    with sqlite3.connect(DB) as con:
        con.row_factory=sqlite3.Row
        rows=con.execute("SELECT * FROM fragments ORDER BY rowid").fetchall()
    # Refit on the persisted corpus in deterministic order; its vocabulary and IDF
    # are identical to the data used to create each persisted vector.
    model=_embedder([row["text"] for row in rows])
    vector=model.transform([query]).toarray()[0].astype("float32")
    result=[]
    for row in rows:
        score=float(np.dot(vector,np.frombuffer(row["vector"],dtype="float32")))
        if score>=min_similarity:
            result.append({k:row[k] for k in ("id","source","title","url","version","year","status","text")} | {"similarity":round(score,4)})
    return sorted(result,key=lambda x:x["similarity"],reverse=True)[:top_k]

def search(query,top_k=5,min_similarity=0.16):
    if backend() == "tfidf":
        return _search_lexical(query,top_k,min_similarity)
    if not index_exists():
        build_index()
    vector = _dense_model().encode([query], normalize_embeddings=True, convert_to_numpy=True).tolist()
    result = _chroma_client().get_collection(COLLECTION).query(
        query_embeddings=vector, n_results=min(top_k, len(list(chunks()))),
        include=["documents","metadatas","distances"],
    )
    found=[]
    for id_,document,metadata,distance in zip(result["ids"][0],result["documents"][0],result["metadatas"][0],result["distances"][0]):
        score=max(0.0,1.0-float(distance))
        if score>=min_similarity:
            found.append({"id":id_,"text":document,**metadata,"similarity":round(score,4)})
    return found
