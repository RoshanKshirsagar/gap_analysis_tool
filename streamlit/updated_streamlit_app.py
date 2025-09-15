# gap list - 


# ID	Area / Function	Current State	Desired Future State	Gap Description	Gap Type(s)	Impact / Risk	Priority (H/M/L)
# G-01	Customer Complaint Process	Manual, email-based process. No tracking.	Automated ticketing system with defined SLAs.	Lack of a formalized, trackable system for handling complaints.	Process, Technology	High customer dissatisfaction; no data for process improvement; risk of losing customers.	High
# G-02	Staff Training	Ad-hoc, informal training by peers.	Formal onboarding and continuous product training program.	Employees lack deep product knowledge to solve complex issues.	Knowledge/Skill, Resource	Low first contact resolution; inconsistent service quality; employee frustration.	High
# G-03	Reporting & Analytics	Manual data export to Excel; reports are created weekly.	Real-time dashboards with predictive analytics.	Inability to monitor performance in real-time or identify trends proactively.	Technology, Performance	Reactive decision-making; missed opportunities for operational improvement.	Medium
# G-04	Data Security	Customer data stored on insecure shared drives.	Data fully encrypted and compliant with GDPR/CCPA.	Non-compliance with data protection regulations.	Compliance	Legal fines; reputational damage; loss of customer trust.	High




# gap --------------

import streamlit as st
import pandas as pd
import json
import google.generativeai as genai
from google.api_core import exceptions
from io import BytesIO

# === SETUP & CONFIGURATION ===
st.set_page_config(
    page_title="RCM Gap Analysis AI",
    page_icon="📊",
    layout="wide"
)

# Initialize session state for the report and file tracking
if 'report_df' not in st.session_state:
    st.session_state.report_df = None
if 'uploaded_file_name' not in st.session_state:
    st.session_state.uploaded_file_name = None

# --- Model and API Key Setup ---
try:
    genai.configure(api_key=st.secrets["GOOGLE_API_KEY"])
    model = genai.GenerativeModel("gemini-2.0-flash") # A valid, fast model
except KeyError:
    st.error("`GOOGLE_API_KEY` not found. Please add it to your `.streamlit/secrets.toml` file.")
    st.stop()
except Exception as e:
    st.error(f"Failed to configure Google AI: {e}")
    st.stop()


# === ADVANCED AI Helper Function with Caching ===
@st.cache_data
def ai_generate_gap_recommendation(_process, _subprocess, _risk, _control):
    """
    Calls the Generative AI model.
    Converts the 'Gap Type' list to a tuple, making the entire output hashable for caching.
    """
    prompt = f"""
            # MISSION
            You are an expert-level GRC Analyst. Your mission is to perform a critical gap analysis on the provided RCM entry, referencing COSO.

            # INPUT DATA
            - **Process:** "{_process}"
            - **Sub-Process:** "{_subprocess}"
            - **Risk Description:** "{_risk}"
            - **Control Description:** "{_control}"

            # TASKS
            1. Identify specific gaps using `Gap Type` from the provided list. You can identify multiple types.
            2. Write a clear `Gap Description` explaining the "why".
            3. Provide a concrete, actionable `Recommendation`.

            # GAP TYPE LIST
            - Risk Articulation Gap, Control Design Gap, Control Precision Gap, Risk-Control Alignment Gap, Segregation of Duties (SoD) Gap, Control Type Gap (Preventive vs. Detective), Control Automation Gap, Monitoring/Oversight Gap, Evidence/Documentation Gap, Missing Control

            # OUTPUT FORMAT
            Your entire response MUST be a single, valid JSON object. Do not include any text or code fences.

            {{
            "Gap Type": ["Type 1", "Type 2"],
            "Gap Description": "A clear, concise explanation of all identified gaps.",
            "Recommendation": "A single, consolidated, and actionable recommendation to address the gaps."
            }}
            """
    text_output = ""
    try:
        generation_config = genai.types.GenerationConfig(candidate_count=1, temperature=0.1)
        response = model.generate_content(prompt, generation_config=generation_config)
        text_output = response.text.strip()
        if text_output.startswith("```json"):
            text_output = text_output[7:-4].strip()
        elif text_output.startswith("```"):
            text_output = text_output[3:-3].strip()
        parsed_json = json.loads(text_output)
        if "Gap Type" in parsed_json and isinstance(parsed_json["Gap Type"], list):
            parsed_json["Gap Type"] = tuple(parsed_json["Gap Type"])
        return {
            "Process": _process, "Sub-Process": _subprocess, "Risk Description": _risk,
            "Control Description": _control, **parsed_json, "Management Response": "",
            "Remediation Timelines": ""
        }
    except json.JSONDecodeError:
        error_message = f"AI Output Error: Failed to decode JSON. Raw AI Output:\n---\n{text_output}\n---"
    except Exception as e:
        error_message = f"An unexpected error occurred: {e}"
    return {
        "Process": _process, "Sub-Process": _subprocess, "Risk Description": _risk,
        "Control Description": _control, "Gap Type": ("Processing Error",),
        "Gap Description": error_message, "Recommendation": "Check logs and retry.",
        "Management Response": "", "Remediation Timelines": ""
    }

# === Utility: Convert DataFrame to Excel ===
def convert_df_to_excel(df):
    output = BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        df_export = df.copy()
        if 'Gap Type' in df_export.columns:
            df_export['Gap Type'] = df_export['Gap Type'].apply(lambda x: ', '.join(x) if isinstance(x, tuple) else x)
        df_export.to_excel(writer, index=False, sheet_name='Gap_Report')
        worksheet = writer.sheets['Gap_Report']
        for i, col in enumerate(df_export.columns):
            col_len = max(df_export[col].astype(str).map(len).max(), len(col)) + 2
            worksheet.set_column(i, i, col_len)
    return output.getvalue()

# === Streamlit App Layout ===

st.title("📊 Advanced RCM Gap Analysis AI")
st.markdown("A smart tool to analyze your Risk and Control Matrix. This process guides you from upload to analysis in a few simple steps.")

# --- STATE 1: VIEWING A REPORT ---
# If a report already exists, display it first and provide an option to start over.
if st.session_state.report_df is not None:
    with st.container(border=True):
        st.header("📝 Step 3: Review Analysis Report")
        st.dataframe(st.session_state.report_df)

        excel_data = convert_df_to_excel(st.session_state.report_df)
        st.download_button(
            label="📥 Download Full Report as Excel",
            data=excel_data,
            file_name="AI_Gap_Analysis_Report.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True
        )

    if st.button("🔄 Analyze New File", use_container_width=True):
        # Reset the state to start over
        st.session_state.report_df = None
        st.session_state.uploaded_file_name = None
        st.rerun()

# --- STATE 2 & 3: UPLOAD AND ANALYZE ---
# This block runs if there is no report being viewed.
else:
    with st.container(border=True):
        st.header("📤 Step 1: Upload RCM File")
        uploaded_file = st.file_uploader(
            "Upload your RCM Excel file",
            type=["xlsx"],
            label_visibility="collapsed"
        )

    if uploaded_file:
        # If a new file is uploaded, clear any old state
        if uploaded_file.name != st.session_state.uploaded_file_name:
            st.session_state.uploaded_file_name = uploaded_file.name
            st.session_state.report_df = None

        try:
            with st.container(border=True):
                st.header("🔍 Step 2: Preview and Analyze")
                uploaded_rcm = pd.read_excel(uploaded_file, engine='openpyxl')
                st.success(f"Successfully loaded {len(uploaded_rcm)} rows from `{uploaded_file.name}`.")

                with st.expander("📂 Click to Preview Uploaded Data"):
                    st.dataframe(uploaded_rcm.head())

                if st.button("🚀 Start AI Analysis", type="primary", use_container_width=True):
                    with st.spinner("🤖 AI is analyzing your RCM... This may take a few moments."):
                        gap_data = []
                        for i, row in uploaded_rcm.iterrows():
                            process = str(row.get("Process", "")).strip()
                            subprocess = str(row.get("Sub-Process", "")).strip()
                            risk = str(row.get("Risk Description", "")).strip()
                            control = str(row.get("Control Description", "")).strip()
                            ai_result = ai_generate_gap_recommendation(process, subprocess, risk, control)
                            gap_data.append(ai_result)

                        st.session_state.report_df = pd.DataFrame(gap_data)
                    st.rerun() # Rerun to display the report in the new state

        except Exception as e:
            st.error(f"An error occurred while processing the file: {e}")
            st.warning("Please ensure your file is valid and has the required columns: `Process`, `Sub-Process`, `Risk Description`, `Control Description`.")



