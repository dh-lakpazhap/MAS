"""Small explicit vocabulary for fictional symptom descriptions.

Only these generic English terms may leave the application as publication-search
keywords. The original text is never sent to external services or JSONL.
"""
import re

PATTERNS = (
    (r'боль\s+в\s+груди|давит\s+в\s+груди|chest\s+pain', 'боль в груди', 'chest pain', True),
    (r'обморок|обморок[аеи]?|потер[яию]\s+сознани|syncope', 'обморок', 'syncope', True),
    (r'выраженн\w*\s+одышк|сильн\w*\s+одышк|задыха|не\s+могу\s+дышать|severe\s+dyspn',
     'выраженная одышка', 'severe dyspnea', True),
    (r'сердцебиен|перебо|тахикард|palpitation',
     'ощущение перебоев или учащённого сердцебиения', 'palpitations', False),
    (r'утомляем|усталост|fatigue', 'утомляемость', 'fatigue', False),
    (r'одышк|dyspn', 'одышка', 'dyspnea', False),
)

def normalize_symptoms(selected, free_text=''):
    """Map choices and short free text to reviewed labels and generic keywords."""
    if not isinstance(free_text,str) or len(free_text)>300:
        raise ValueError('Описание признаков должно быть короче 300 символов.')
    combined=' '.join(selected or [])+' '+free_text
    labels=[]; terms=[]; alarms=[]
    for pattern,label,term,alarm in PATTERNS:
        if re.search(pattern,combined,re.I):
            labels.append(label)
            terms.append(term)
            if alarm:alarms.append(label)
    return {'labels':labels,'terms':terms,'alarms':alarms,
            'unrecognized':bool(free_text.strip()) and not any(re.search(p,free_text,re.I) for p,*_ in PATTERNS)}
