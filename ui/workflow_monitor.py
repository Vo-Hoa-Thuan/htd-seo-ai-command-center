"""A read-only fragment: refresh status without re-running START ALL or API calls."""
from services.workflow_status import workflow_snapshot
from ui.workflow_visuals import build_workflow_board,build_activity_timeline


def render_workflow_diagnostics(view):
    import streamlit as st
    issue=view.get('provider_issue') or {}
    if issue:
        st.write(issue['message'])
        st.code(issue['code']+' · '+issue['model']+' · HTTP '+str(issue['http_status']))
        st.caption('Ghi nhận: '+issue['observed']+' · '+issue['source'])
    waiting=view.get('qa_waiting') or {}
    if waiting:
        st.write('Bản thảo đã lưu, chưa đủ điều kiện duyệt:')
        st.dataframe([{'Bản thảo':r['draft_id'],'Từ khóa':r['keyword'],'Mã chặn':r['reason'],'Nguyên nhân':r['message'],
                       'Phần đã xác minh':str(r.get('completed_parts',0))+'/'+str(r.get('total_parts',0)) if r.get('total_parts') else 'Chưa bắt đầu'} for r in waiting['items']],use_container_width=True,hide_index=True)
    st.dataframe(view['rows'],use_container_width=True,hide_index=True)
    st.caption('Trạng thái gần nhất của từng công đoạn. Chi phí là dự phòng, không phải hóa đơn.')
    st.button('🔄 Cập nhật tiến độ',key='refresh_workflow_monitor')


def render_workflow_monitor(db,auto_refresh=True,details=True):
    import streamlit as st

    def panel():
        from ui.theme import is_dark_mode
        view=workflow_snapshot(db);dark=is_dark_mode()
        st.markdown(build_workflow_board(view,dark),unsafe_allow_html=True)
        if details:
            with st.expander('Nhật ký hoạt động gần đây',expanded=False):
                st.markdown(build_activity_timeline(view,dark),unsafe_allow_html=True)
            with st.expander('Chẩn đoán và dữ liệu chi tiết',expanded=False):
                render_workflow_diagnostics(view)
        return view
    if auto_refresh:return st.fragment(run_every=3)(panel)()
    return panel()
