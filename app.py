import os
import requests
import streamlit as st

API_URL = os.getenv("API_URL", "http://localhost:8000")

st.set_page_config(
    page_title="Developer Onboarding Assistant",
    layout="wide",
)

st.title("Developer Onboarding Assistant")
st.info(
    "First request may take longer than usual while backend services initialize."
)


def _get_session() -> requests.Session:
    if "api_session" not in st.session_state:
        st.session_state["api_session"] = requests.Session()
    return st.session_state["api_session"]


def _ensure_guest_session(force_refresh: bool = False) -> requests.Session:
    sess = _get_session()
    if force_refresh or not st.session_state.get("guest_initialized"):
        resp = sess.post(f"{API_URL}/guest/session", timeout=30)
        resp.raise_for_status()
        st.session_state["guest_initialized"] = True
        st.session_state.pop("conv_id", None)
    return sess


def _request_with_guest_retry(method: str, path: str, **kwargs) -> requests.Response:
    sess = _ensure_guest_session()
    resp = sess.request(method, f"{API_URL}{path}", **kwargs)
    if resp.status_code == 401:
        sess = _ensure_guest_session(force_refresh=True)
        resp = sess.request(method, f"{API_URL}{path}", **kwargs)
    return resp


def _ensure_guest_conversation() -> int:
    if st.session_state.get("conv_id"):
        return st.session_state["conv_id"]
    resp = _request_with_guest_retry(
        "POST",
        "/conversations",
        json={"title": "Streamlit Guest Chat"},
        timeout=30,
    )
    resp.raise_for_status()
    conv_id = resp.json()["id"]
    st.session_state["conv_id"] = conv_id
    return conv_id


# Layout
left, right = st.columns([1, 3])

# -------------------------
# Left Panel - Documents
# -------------------------
with left:
    st.subheader("Documents")

    uploaded_file = st.file_uploader(
        "Upload project documents",
        type=["pdf", "txt", "md"],
    )

    if uploaded_file:
        st.success(uploaded_file.name)

        if st.button("Index Document/ Upload Document", use_container_width=True):
            files = {
                "file": (
                    uploaded_file.name,
                    uploaded_file.getvalue(),
                    uploaded_file.type,
                )
            }

            try:
                progress = st.progress(0)
                progress.progress(20)
                conv_id = _ensure_guest_conversation()
                response = _request_with_guest_retry(
                    "POST",
                    "/upload",
                    files=files,
                    timeout=120,
                )
                progress.progress(100)

                if response.status_code == 200:
                    data = response.json()
                    if data.get("document_id"):
                        _request_with_guest_retry(
                            "POST",
                            f"/conversations/{conv_id}/documents/{data['document_id']}",
                            timeout=30,
                        )
                    st.info(f"Indexed {data['chunks']} chunks")
                else:
                    st.error(response.text)
            except Exception as e:
                st.error(str(e))

# -------------------------
# Right Panel - Chat
# -------------------------
with right:
    st.subheader("Chat")

    question = st.text_input("Ask a question about your documents")

    if st.button("Ask"):
        try:
            conv_id = _ensure_guest_conversation()
            response = _request_with_guest_retry(
                "POST",
                "/ask",
                json={"question": question, "conversation_id": conv_id},
                timeout=120,
            )

            if response.status_code == 200:
                result = response.json()
                st.markdown("### Answer")
                st.write(result["answer"])
                st.markdown("### Sources")
                for source in result["sources"]:
                    st.write(f"- {source}")
            else:
                st.error(response.text)
        except Exception as e:
            st.error(str(e))
