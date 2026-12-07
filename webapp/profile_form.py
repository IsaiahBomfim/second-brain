"""The profile form, on the Finder page (first-visit set-up and Edit profile).

Every field is a widget with a "pf_" key, so reading a resume can fill them in before
you review and save. Nothing is saved until you press Save.
"""

from datetime import date

import pandas as pd
import streamlit as st

import student_profile as sp
from config import RESUME_MAX_MB
from webapp import access, data

P = "pf_"                      # widget key prefix
EXP_EDITOR = P + "exp_editor"  # the experience table's own (edits) state
state = st.session_state


def _years():
    this = date.today().year
    return list(range(this - 1, this + 7))


def _put(profile):
    """Show a profile in the form."""
    p = sp.clean(profile) if profile else sp.empty_profile()
    for field in ("name", "school", "majors", "grad_year", "roles", "industries", "locations",
                  "remote_ok", "target_companies", "skills"):
        state[P + field] = p[field]
    state[P + "experience"] = p["experience"]   # the table's starting rows (not a widget)
    state.pop(EXP_EDITOR, None)                   # forget edits made to the old rows


def _load_once():
    """Fill the form from your saved profile when it first shows. Also after visiting
    another page (Streamlit forgets a widget's value on any run that doesn't draw it)
    and after switching demo mode (a different profile)."""
    who = data.profile_email()
    if state.get(P + "for") != who or P + "name" not in state:
        _put(data.profile())
        state[P + "for"] = who


def reset():
    """Forget unsaved changes: the next render fills in what's saved again."""
    state.pop(P + "name", None)


def _read_resume():
    """'Fill in from resume' tapped: ask Claude, then merge into the form for review."""
    upload = state.get(P + "resume")
    if upload is None:
        state[P + "notice"] = ("error", "Choose your resume PDF first.")
        return
    try:
        with st.spinner("Reading your resume…"):
            found = data.read_resume(upload.getvalue())
    except Exception as exc:     # show it, keep what's in the form
        state[P + "notice"] = ("error", f"Couldn't read the resume: {exc}")
        return
    current = {f: state.get(P + f) for f in ("name", "school", "majors", "grad_year", "skills")}
    current["experience"] = state.get(P + "experience") or []
    merged = sp.merge_resume(current, found)
    for field in ("name", "school", "majors", "grad_year", "skills"):
        state[P + field] = merged[field]
    if found.get("experience"):
        state[P + "experience"] = merged["experience"]
        state.pop(EXP_EDITOR, None)
    n_skills, n_exp = len(found.get("skills") or []), len(found.get("experience") or [])
    demo_note = " (Demo mode: this is a sample, your file wasn't read.)" if data.is_demo() else ""
    state[P + "notice"] = ("success", f"Found {n_skills} skills and {n_exp} experience entries. "
                                      f"Check everything below, then Save.{demo_note}")


def _options(suggestions, field):
    """Suggestions plus whatever is already picked (so typed-in values stay valid)."""
    picked = state.get(P + field) or []
    return list(dict.fromkeys([*suggestions, *picked]))


def render(save_label="Save profile"):
    """Draw the form. Returns True on the run the profile was saved."""
    _load_once()
    companies = sorted({c["name"] for c in data.companies() if c.get("name")}, key=str.lower)

    with st.container(border=True):
        st.subheader("About you", anchor=False)
        with st.container(horizontal=True):
            st.text_input("Name", key=P + "name", placeholder="Your full name")
            st.text_input("School", key=P + "school", placeholder="e.g. Bentley University")
        with st.container(horizontal=True):
            st.multiselect("Major(s)", _options(sp.MAJOR_OPTIONS, "majors"), key=P + "majors",
                           accept_new_options=True, placeholder="Pick or type")
            years = sorted(set(_years()) | ({state[P + "grad_year"]} if state.get(P + "grad_year") else set()))
            st.selectbox("Graduation year", years, key=P + "grad_year", index=None,
                         placeholder="Pick a year")

    with st.container(border=True):
        st.subheader("What you're looking for", anchor=False)
        st.multiselect("Roles", _options(sp.ROLE_OPTIONS, "roles"), key=P + "roles",
                       accept_new_options=True, placeholder="e.g. Data Analyst",
                       help="Used to find and rank internships. Type your own if it's not listed.")
        st.pills("Industries", _options(sp.INDUSTRY_OPTIONS, "industries"), selection_mode="multi",
                 key=P + "industries")
        st.multiselect("Locations", _options(sp.LOCATION_OPTIONS, "locations"), key=P + "locations",
                       accept_new_options=True, placeholder="Cities you'd work in")
        st.toggle("Open to remote", key=P + "remote_ok")
        st.multiselect("Target companies", _options(companies, "target_companies"),
                       key=P + "target_companies", accept_new_options=True,
                       placeholder="Pick from your network or type any company",
                       help="Companies you'd most like to work for. They get watched first.")

    with st.container(border=True):
        st.subheader("Skills and experience", anchor=False)
        if access.is_viewer():      # viewer access never uploads anything
            st.caption("Resume upload is turned off for viewer access. Add skills and experience "
                       "by hand below.")
        else:
            st.caption("Optional: upload your resume and Claude fills in your skills and experience "
                       "for you to check. The PDF is read once and never saved."
                       + (" In demo mode the file isn't read or sent anywhere; a sample fills in."
                          if data.is_demo() else ""))
            with st.container(horizontal=True, vertical_alignment="bottom"):
                st.file_uploader("Resume (PDF)", type="pdf", key=P + "resume",
                                 max_upload_size=RESUME_MAX_MB)
                st.button("Fill in from resume", icon=":material/auto_awesome:", key=P + "read",
                          on_click=_read_resume)
        notice = state.pop(P + "notice", None)
        if notice:
            (st.success if notice[0] == "success" else st.error)(notice[1])
        st.multiselect("Skills", _options([], "skills"), key=P + "skills", accept_new_options=True,
                       placeholder="e.g. Python, SQL, Tableau")
        rows = pd.DataFrame(state.get(P + "experience") or [], columns=list(sp.EXPERIENCE_FIELDS))
        edited = st.data_editor(
            rows, key=EXP_EDITOR, num_rows="dynamic", hide_index=True,
            column_config={
                "title": st.column_config.TextColumn("Title", width="medium"),
                "organization": st.column_config.TextColumn("Organization", width="medium"),
                "dates": st.column_config.TextColumn("Dates", width="small"),
                "highlights": st.column_config.TextColumn("What you did", width="large"),
            },
            placeholder="", alt="Your experience: title, organization, dates and what you did",
        )
        st.caption("Experience: tap a cell to edit; add or delete rows at the bottom of the table.")

    if st.button(save_label, type="primary", icon=":material/save:", key=P + "save", width="stretch"):
        fields = {f: state.get(P + f) for f in ("name", "school", "majors", "grad_year", "roles",
                                                "industries", "locations", "remote_ok",
                                                "target_companies", "skills")}
        fields["experience"] = edited.fillna("").to_dict("records")
        if not (fields["roles"] or fields["school"]):
            st.error("Add at least one role you're looking for (or your school), then Save.")
            return False
        data.save_profile(fields)
        state[P + "experience"] = sp.clean(fields)["experience"]
        state.pop(EXP_EDITOR, None)
        return True
    return False
