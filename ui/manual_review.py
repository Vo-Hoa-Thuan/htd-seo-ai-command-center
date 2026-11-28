"""A button requests saved-draft QA; merely viewing this control makes no API call."""
import streamlit as st


def render_review_controls(db, draft_id):
    if st.button('Chạy / tiếp tục QA đầy đủ cho bài này', key=f'full_qa_saved_{draft_id}'):
        from core.orchestrator import orchestrator
        from services.draft_review import request_review
        try:
            request_review(db, draft_id, orchestrator)
            st.success('Đã xếp QA vào hàng đợi. Groq Free tự tiếp tục khi tới lượt; không viết bài mới hoặc gửi WordPress.')
        except (ValueError, PermissionError) as exc:
            st.error(str(exc))

    @st.fragment(run_every=3)
    def status():
        row = db.fetch_one("SELECT status,result_json FROM workflow_jobs WHERE job_type='manual_draft_review' AND json_extract(input_json,'$.draft_id')=? ORDER BY id DESC LIMIT 1", (draft_id,))
        if row:
            import json
            result = json.loads(row.get('result_json') or '{}')
            st.caption('QA bài này: ' + row['status'] + (' · ' + result['reason'] if result.get('reason') else ''))
        st.caption('Chờ QA xong, tải lại trang để xem kết quả mới. Dừng an toàn và tạm dừng vẫn có hiệu lực.')
    status()
