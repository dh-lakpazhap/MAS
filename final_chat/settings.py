"""Read configuration from environment or Streamlit secrets without logging it."""
import os


def get_setting(name, default=""):
    value = os.getenv(name)
    if value is not None:
        return value
    try:
        import streamlit as st
        from streamlit.runtime.scriptrunner import get_script_run_ctx
        if get_script_run_ctx(suppress_warning=True) is None:
            return default
        return str(st.secrets.get(name, default))
    except (FileNotFoundError, KeyError, ImportError):
        return default
