"""
app.py
------
MonoGen — Automated Monograph Generation
Streamlit UI entry point. Contains ONLY UI code.
All template and monograph logic lives in core/ and utils/.

Pages:
  📄 Template Builder  — extract from docs, generate from description, refine
  📁 Monograph Builder — pick template, refine, upload sources, generate

Run:
    streamlit run app.py

Required env:
    GROQ_API_KEY

Optional env:
    GROQ_CHAT_MODEL  (default: llama-3.3-70b-versatile)
"""

import json

import streamlit as st

from core.template    import (extract_from_docs, generate_from_description,
                               refine, save_template, load_template,
                               list_saved, delete_template)
from core.monograph   import run as run_monograph
from core.exporter    import to_json_bytes, to_docx_bytes
from utils.async_runner import run_async
from config           import SUPPORTED_EXTENSIONS

# ── Page config ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="MonoGen · Monograph Generation",
    page_icon="📋",
    layout="wide",
)


# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.title("📋 MonoGen")
    st.caption("Automated Monograph Generation")
    st.divider()

    page = st.radio(
        "Navigation",
        ["📄 Template Builder", "📁 Monograph Builder"],
        label_visibility="collapsed",
    )
    st.divider()
    st.caption(
        "**Template Builder**\n"
        "Build a reusable template by uploading example documents "
        "or describing the document type in plain language. "
        "Refine at any point.\n\n"
        "**Monograph Builder**\n"
        "Choose a template, optionally refine it, upload your source "
        "documents, and generate a fully populated monograph."
    )


# ── Shared helpers ────────────────────────────────────────────────────────────

def _make_log_cb(placeholder) -> callable:
    """Return a progress callback that appends to a code block in the UI."""
    lines: list[str] = []
    def cb(msg: str) -> None:
        lines.append(msg)
        placeholder.code("\n".join(lines[-30:]), language=None)
    return cb


def _completeness_badge(ratio: float) -> str:
    pct = int(ratio * 100)
    bar = "█" * (pct // 10) + "░" * (10 - pct // 10)
    color = "🟢" if pct >= 75 else "🟡" if pct >= 40 else "🔴"
    return f"{color} {bar} {pct}%"


# ── Template preview widget ───────────────────────────────────────────────────

def _render_template(template: dict) -> None:
    sections     = template.get("sections", [])
    total_fields = sum(len(s.get("fields", [])) for s in sections)
    mandatory    = sum(1 for s in sections if s.get("mandatory"))

    c1, c2, c3 = st.columns(3)
    c1.metric("Sections",     len(sections))
    c2.metric("Total fields", total_fields)
    c3.metric("Mandatory",    mandatory)

    for sec in sections:
        cov  = sec.get("coverage_ratio", 1.0)
        lock = "🔒" if sec.get("mandatory") else "⚪"
        with st.expander(
            f"{lock} {sec['section_name']}  —  {_completeness_badge(cov)}",
            expanded=False,
        ):
            cl, cr = st.columns(2)
            cl.markdown(f"**Purpose:** {sec.get('purpose','—')}")
            cl.markdown(f"**Style:** {sec.get('writing_style','—')} / {sec.get('tone','—')}")
            cr.markdown(f"**Length:** {sec.get('expected_length','—')}")
            cr.markdown(f"**Evidence:** {sec.get('evidence_policy','—')}")
            for f in sec.get("fields", []):
                st.markdown(
                    f"  `{f['key']}` **{f['label']}** "
                    f"*({f.get('data_type','string')})* — {f.get('description','')}"
                )

    with st.expander("Raw JSON", expanded=False):
        st.json(template)


# ── Monograph results widget ──────────────────────────────────────────────────

def _render_monograph(mono: dict, key_suffix: str = "") -> None:
    overall = mono.get("overall_completeness", 0)
    c1, c2, c3 = st.columns(3)
    c1.metric("Overall completeness", f"{overall:.0%}")
    c2.metric("Sections",             len(mono.get("sections", [])))
    c3.metric("Source files",         len(mono.get("metadata", {}).get("source_files", [])))

    st.subheader("Section completeness")
    for sec in mono.get("sections", []):
        ca, cb = st.columns([4, 1])
        ca.markdown(f"**{sec['section_name']}**")
        cb.markdown(_completeness_badge(sec.get("section_completeness", 0)))

    st.subheader("Field details")
    STATUS_ICON = {"found": "✅", "partial": "⚡", "not_found": "❌"}

    for sec in mono.get("sections", []):
        comp = sec.get("section_completeness", 0)
        with st.expander(
            f"{sec['section_name']}  —  {comp:.0%}",
            expanded=False,
        ):
            meta = sec.get("_field_meta", {})
            for fk, fv in sec.get("fields", {}).items():
                if not isinstance(fv, dict):
                    continue
                label  = meta.get(fk, {}).get("label", fk)
                status = fv.get("status", "not_found")
                value  = fv.get("value")
                dtype  = meta.get(fk, {}).get("data_type", "string")
                conf   = fv.get("confidence", 0)
                note   = fv.get("note", "")
                icon   = STATUS_ICON.get(status, "❓")

                st.markdown(
                    f"**{icon} {label}** "
                    f"<span style='color:grey;font-size:0.85em'>"
                    f"[{dtype}] · {conf:.0%} confidence</span>",
                    unsafe_allow_html=True,
                )

                if value is None:
                    st.caption("Not found in source documents.")
                elif dtype == "list" and isinstance(value, list):
                    for item in value:
                        st.markdown(f"  - {item}")
                elif dtype == "boolean" and isinstance(value, dict):
                    st.markdown("**True ✓**" if value.get("value") else "**False ✗**")
                    if value.get("justification"):
                        st.caption(value["justification"])
                elif dtype in ("object", "dict") and isinstance(value, dict):
                    st.json(value)
                else:
                    st.info(str(value))

                if note:
                    st.caption(f"Note: {note}")
                st.markdown("---")

    # ── Downloads ─────────────────────────────────────────────────────────────
    st.subheader("⬇️ Export")
    cj, cd = st.columns(2)

    cj.download_button(
        "Download JSON",
        data=to_json_bytes(mono),
        file_name="monograph.json",
        mime="application/json",
        use_container_width=True,
        key=f"dl_json_{key_suffix}",
    )

    try:
        docx_bytes = to_docx_bytes(mono)
        cd.download_button(
            "Download DOCX",
            data=docx_bytes,
            file_name="monograph.docx",
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            use_container_width=True,
            key=f"dl_docx_{key_suffix}",
        )
    except Exception as exc:
        cd.caption(f"DOCX export unavailable: {exc}")


# ═════════════════════════════════════════════════════════════════════════════
# PAGE: TEMPLATE BUILDER
# ═════════════════════════════════════════════════════════════════════════════

def page_template_builder() -> None:
    st.header("📄 Template Builder")
    st.caption(
        "Upload example documents to extract a template structure, "
        "or describe the document type to generate one from scratch. "
        "Refine with plain-language instructions at any point."
    )

    # ── Source: upload or describe ────────────────────────────────────────────
    uploaded = st.file_uploader(
        "Upload example documents (optional)",
        type=SUPPORTED_EXTENSIONS,
        accept_multiple_files=True,
        key="tb_upload",
    )
    tmpl_name = st.text_input("Template name", "my_template", key="tb_name")

    if uploaded:
        st.write(", ".join(f"`{u.name}`" for u in uploaded))
        if st.button("🚀 Extract template from documents", type="primary", key="tb_extract"):
            log_box = st.empty()
            with st.spinner("Extracting…"):
                try:
                    t = run_async(extract_from_docs(
                        uploaded, progress_cb=_make_log_cb(log_box)
                    ))
                    if t:
                        st.session_state["tb_template"] = t
                        st.success("Template extracted!")
                    else:
                        st.error("LLM returned an empty template. Try adding more content to the documents.")
                except Exception as exc:
                    st.error(f"Extraction failed: {exc}")

    else:
        st.info("No documents uploaded — describe the document type below to generate a template.")
        desc = st.text_area(
            "Describe the document type",
            placeholder=(
                "e.g. 'Regulatory drug monograph for an NDA submission'\n"
                "or 'Clinical study report for a Phase III oncology trial'\n"
                "or 'Technical white paper for a medical device'"
            ),
            height=100,
            key="tb_desc",
        )
        if st.button(
            "🧠 Generate template from description",
            type="primary",
            key="tb_gen",
            disabled=not (desc or "").strip(),
        ):
            log_box = st.empty()
            with st.spinner("Generating…"):
                try:
                    t = run_async(generate_from_description(
                        desc.strip(), progress_cb=_make_log_cb(log_box)
                    ))
                    if t:
                        st.session_state["tb_template"] = t
                        st.success("Template generated!")
                    else:
                        st.error("LLM returned an empty template. Try a more specific description.")
                except Exception as exc:
                    st.error(f"Generation failed: {exc}")

    if "tb_template" not in st.session_state:
        return

    # ── Refinement ────────────────────────────────────────────────────────────
    st.divider()
    st.subheader("✏️ Refine (optional)")
    ref_prompt = st.text_area(
        "Refinement instruction",
        placeholder=(
            "e.g. 'Add a detailed pharmacokinetics section with ADME fields'\n"
            "or 'Make the tone more formal and add regulatory submission fields'\n"
            "or 'This is for a paediatric population — add weight and age-band fields'"
        ),
        height=90,
        key="tb_ref",
    )
    if st.button(
        "✏️ Apply refinement",
        key="tb_ref_run",
        disabled=not (ref_prompt or "").strip(),
    ):
        log_box = st.empty()
        with st.spinner("Refining…"):
            try:
                refined = run_async(refine(
                    st.session_state["tb_template"],
                    ref_prompt.strip(),
                    progress_cb=_make_log_cb(log_box),
                ))
                st.session_state["tb_template"] = refined
                st.success("Refined!")
                st.rerun()
            except Exception as exc:
                st.error(f"Refinement failed: {exc}")

    # ── Preview ───────────────────────────────────────────────────────────────
    st.divider()
    st.subheader("Template preview")
    _render_template(st.session_state["tb_template"])

    # ── Save / download ───────────────────────────────────────────────────────
    st.divider()
    cs, cb_save, cb_dl = st.columns([3, 1, 1])
    save_as = cs.text_input("Save as", tmpl_name, key="tb_save_as")

    if cb_save.button("💾 Save", key="tb_save_btn"):
        try:
            path = save_template(st.session_state["tb_template"], save_as)
            st.success(f"Saved: `{path}`")
            st.rerun()
        except Exception as exc:
            st.error(f"Save failed: {exc}")

    cb_dl.download_button(
        "⬇️ JSON",
        data=to_json_bytes(st.session_state["tb_template"]),
        file_name=f"{save_as}.json",
        mime="application/json",
        key="tb_dl",
    )

    # ── Delete saved templates ────────────────────────────────────────────────
    saved = list_saved()
    if saved:
        st.divider()
        with st.expander("🗑️ Delete a saved template", expanded=False):
            to_del = st.selectbox("Select template to delete", saved, key="tb_del_sel")
            if st.button("Delete", key="tb_del_btn", type="primary"):
                delete_template(to_del)
                st.success(f"Deleted `{to_del}`")
                st.rerun()


# ═════════════════════════════════════════════════════════════════════════════
# PAGE: MONOGRAPH BUILDER
# ═════════════════════════════════════════════════════════════════════════════

def page_monograph_builder() -> None:
    st.header("📁 Monograph Builder")
    st.caption(
        "Choose a template, optionally refine it, upload your source documents, "
        "then generate a fully populated monograph with completeness scoring."
    )

    # ── Step 1: Choose template ───────────────────────────────────────────────
    st.subheader("Step 1 — Template")

    mode = st.radio(
        "Template source",
        ["📂 Saved template", "⬆️ Upload JSON", "🧠 Generate from description"],
        horizontal=True,
        key="mb_mode",
        label_visibility="collapsed",
    )

    incoming: dict | None = None

    if mode == "📂 Saved template":
        saved = list_saved()
        if not saved:
            st.warning("No saved templates yet. Use the Template Builder or switch mode.")
        else:
            sel = st.selectbox("Select template", saved, key="mb_sel")
            try:
                incoming = load_template(sel)
            except Exception as exc:
                st.error(f"Could not load template: {exc}")

    elif mode == "⬆️ Upload JSON":
        uf = st.file_uploader("Upload template JSON", type=["json"], key="mb_up_tmpl")
        if uf:
            try:
                incoming = json.loads(uf.getvalue())
            except Exception as exc:
                st.error(f"Invalid JSON: {exc}")

    elif mode == "🧠 Generate from description":
        desc = st.text_area(
            "Describe the document type",
            height=90,
            key="mb_desc",
        )
        if st.button(
            "Generate template",
            key="mb_gen_tmpl",
            type="primary",
            disabled=not (desc or "").strip(),
        ):
            log_box = st.empty()
            with st.spinner("Generating…"):
                try:
                    t = run_async(generate_from_description(
                        desc.strip(), progress_cb=_make_log_cb(log_box)
                    ))
                    if t:
                        st.session_state["mb_generated"] = t
                        st.success("Template generated!")
                    else:
                        st.error("Generation returned empty. Try a more specific description.")
                except Exception as exc:
                    st.error(f"Failed: {exc}")

        if "mb_generated" in st.session_state:
            incoming = st.session_state["mb_generated"]

    if incoming:
        st.session_state["mb_active"] = incoming

    if "mb_active" not in st.session_state:
        st.info("Choose or generate a template above to continue.")
        return

    active = st.session_state["mb_active"]

    with st.expander(
        f"Active template: **{active.get('document_type', '—')}** "
        f"({len(active.get('sections', []))} sections)",
        expanded=False,
    ):
        _render_template(active)

    # ── Step 2: Refine template ───────────────────────────────────────────────
    st.divider()
    st.subheader("Step 2 — Refine template (optional)")
    ref_prompt = st.text_area(
        "Refinement instruction",
        placeholder="e.g. 'Add a benefit-risk summary section with structured fields'",
        height=80,
        key="mb_ref",
    )
    if st.button(
        "✏️ Apply refinement",
        key="mb_ref_run",
        disabled=not (ref_prompt or "").strip(),
    ):
        log_box = st.empty()
        with st.spinner("Refining…"):
            try:
                refined = run_async(refine(
                    st.session_state["mb_active"],
                    ref_prompt.strip(),
                    progress_cb=_make_log_cb(log_box),
                ))
                st.session_state["mb_active"] = refined
                st.success("Refined!")
                st.rerun()
            except Exception as exc:
                st.error(f"Refinement failed: {exc}")

    # ── Step 3: Source documents ──────────────────────────────────────────────
    st.divider()
    st.subheader("Step 3 — Source documents")
    docs = st.file_uploader(
        "Upload the documents to generate the monograph from",
        type=SUPPORTED_EXTENSIONS,
        accept_multiple_files=True,
        key="mb_docs",
    )
    if not docs:
        st.info("Upload at least one source document to continue.")
        return

    st.write(", ".join(f"`{d.name}`" for d in docs))

    # ── Step 4: Generate ──────────────────────────────────────────────────────
    st.divider()
    st.subheader("Step 4 — Generate")

    if st.button("🚀 Generate Monograph", type="primary", key="mb_run"):
        log_box = st.empty()
        with st.spinner("Running generation pipeline…"):
            try:
                mono = run_async(run_monograph(
                    st.session_state["mb_active"],
                    docs,
                    progress_cb=_make_log_cb(log_box),
                ))
                st.session_state["mb_mono"] = mono
                st.success(
                    f"Monograph generated — "
                    f"overall completeness: {mono.get('overall_completeness', 0):.0%}"
                )
            except Exception as exc:
                st.error(f"Pipeline failed: {exc}")

    if "mb_mono" in st.session_state:
        st.divider()
        st.subheader("Results")
        _render_monograph(st.session_state["mb_mono"], key_suffix="mb")


# ── Router ─────────────────────────────────────────────────────────────────────
if page == "📄 Template Builder":
    page_template_builder()
else:
    page_monograph_builder()
