import streamlit as st
import requests

API = "http://localhost:8000"

st.set_page_config(page_title="AI Chat", layout="wide")
st.title("🤖 AI Chat App")

with st.sidebar:
    st.header("💬 Conversations")

    if st.button("➕ New Chat", use_container_width=True):
        r = requests.post(f"{API}/threads", json={"title": "New Chat"})
        if r.ok:
            st.session_state.active_thread = r.json()["id"]
            st.rerun()

    st.divider()

    threads_resp = requests.get(f"{API}/threads")
    threads = threads_resp.json() if threads_resp.ok else []

    if not threads:
        st.info("No chats yet. Click ➕ New Chat to start.")
    else:
        for t in threads:
            col1, col2 = st.columns([5, 1])
            with col1:
                label = t["title"][:28] + "…" if len(t["title"]) > 28 else t["title"]
                is_active = st.session_state.get("active_thread") == t["id"]
                if st.button(
                    f"{'▶ ' if is_active else ''}{label}",
                    key=f"thread_{t['id']}",
                    use_container_width=True,
                ):
                    st.session_state.active_thread = t["id"]
                    st.rerun()
            with col2:
                if st.button("🗑", key=f"del_{t['id']}"):
                    requests.delete(f"{API}/threads/{t['id']}")
                    if st.session_state.get("active_thread") == t["id"]:
                        st.session_state.pop("active_thread", None)
                    st.rerun()

    st.divider()
    with st.expander("🧠 Global Memory (all chats)", expanded=False):
        mem_resp = requests.get(f"{API}/memory")
        if mem_resp.ok:
            summary = mem_resp.json().get("summary", "")
            if summary:
                st.caption(summary)
            else:
                st.caption("Memory is empty — start chatting!")
        else:
            st.caption("Could not load memory.")

if "active_thread" not in st.session_state:
    st.info("👈 Select or create a chat thread from the sidebar to get started.")
    st.stop()

thread_id = st.session_state.active_thread

msgs_resp = requests.get(f"{API}/threads/{thread_id}/messages")
messages = msgs_resp.json() if msgs_resp.ok else []

if not messages:
    st.caption("No messages yet — say something!")
for msg in messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

user_input = st.chat_input("Type your message…")
if user_input:
    with st.chat_message("user"):
        st.markdown(user_input)

    with st.spinner("Thinking…"):
        resp = requests.post(
            f"{API}/chat",
            json={"thread_id": thread_id, "user_message": user_input},
        )

    if resp.ok:
        with st.chat_message("assistant"):
            st.markdown(resp.json()["reply"])
        st.rerun()
    else:
        st.error(f"API error: {resp.text}")