from flask import Flask, render_template, request, session, redirect, url_for, send_file, flash, jsonify
import pandas as pd
import json
import google.generativeai as genai
from io import BytesIO
import os
from werkzeug.utils import secure_filename
import uuid

app = Flask(__name__)
app.secret_key = 'your-secret-key-here'  # Replace with a secure secret key
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max file size

# Ensure upload directory exists
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# Configure Google AI
try:
    genai.configure(api_key="AIzaSyD7CZpfOHeAjH5HgPZn43bpujU9enDKvso")  # Replace with actual API key
    model = genai.GenerativeModel("gemini-1.5-flash")
except Exception as e:
    print(f"Failed to configure Google AI: {e}")


# Simple in-memory cache (use Redis for production)
analysis_cache = {}

def ai_generate_gap_recommendation(process, subprocess, risk, control):
    # Create cache key
    cache_key = f"{process}_{subprocess}_{risk}_{control}"
    
    if cache_key in analysis_cache:
        return analysis_cache[cache_key]
    
    # Same AI logic as Streamlit version
    prompt = f"""
            # MISSION
            You are an expert-level GRC Analyst. Your mission is to perform a critical gap analysis on the provided RCM entry, referencing COSO.

            # INPUT DATA
            - **Process:** "{process}"
            - **Sub-Process:** "{subprocess}"
            - **Risk Description:** "{risk}"
            - **Control Description:** "{control}"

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
    
    try:
        generation_config = genai.types.GenerationConfig(candidate_count=1, temperature=0.1)
        response = model.generate_content(prompt, generation_config=generation_config)
        text_output = response.text.strip()
        
        # Clean JSON response
        if text_output.startswith("```json"):
            text_output = text_output[7:-4].strip()
        elif text_output.startswith("```"):
            text_output = text_output[3:-3].strip()
            
        parsed_json = json.loads(text_output)
        
        result = {
            "Process": process,
            "Sub-Process": subprocess,
            "Risk Description": risk,
            "Control Description": control,
            **parsed_json,
            "Management Response": "",
            "Remediation Timelines": ""
        }
        
        # Cache the result
        analysis_cache[cache_key] = result
        return result
        
    except Exception as e:
        return {
            "Process": process,
            "Sub-Process": subprocess,
            "Risk Description": risk,
            "Control Description": control,
            "Gap Type": ["Processing Error"],
            "Gap Description": f"Error: {str(e)}",
            "Recommendation": "Check logs and retry.",
            "Management Response": "",
            "Remediation Timelines": ""
        }

def convert_df_to_excel(df):
    # Same function as original
    output = BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        df_export = df.copy()
        if 'Gap Type' in df_export.columns:
            df_export['Gap Type'] = df_export['Gap Type'].apply(
                lambda x: ', '.join(x) if isinstance(x, list) else x
            )
        df_export.to_excel(writer, index=False, sheet_name='Gap_Report')
        worksheet = writer.sheets['Gap_Report']
        for i, col in enumerate(df_export.columns):
            col_len = max(df_export[col].astype(str).map(len).max(), len(col)) + 2
            worksheet.set_column(i, i, col_len)
    return output.getvalue()



@app.route('/')
def index():
    # Check if there's an existing report in session
    if 'report_data' in session and session['report_data']:
        return redirect(url_for('view_report'))
    return render_template('index.html')

@app.route('/upload', methods=['POST'])
def upload_file():
    if 'file' not in request.files:
        flash('No file selected')
        return redirect(url_for('index'))
    
    file = request.files['file']
    if file.filename == '':
        flash('No file selected')
        return redirect(url_for('index'))
    
    if file and file.filename.endswith('.xlsx'):
        # Generate unique filename
        filename = secure_filename(f"{uuid.uuid4()}_{file.filename}")
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)
        
        try:
            # Load and validate Excel file
            df = pd.read_excel(filepath, engine='openpyxl')
            required_columns = ['Process', 'Sub-Process', 'Risk Description', 'Control Description']
            
            if not all(col in df.columns for col in required_columns):
                flash(f'Missing required columns: {required_columns}')
                os.remove(filepath)  # Clean up
                return redirect(url_for('index'))
            
            # Store file info in session
            session['uploaded_file'] = filename
            session['file_path'] = filepath
            session['row_count'] = len(df)
            session['preview_data'] = df.head().to_html(classes='table table-striped')
            
            return redirect(url_for('preview'))
            
        except Exception as e:
            flash(f'Error processing file: {str(e)}')
            if os.path.exists(filepath):
                os.remove(filepath)
            return redirect(url_for('index'))
    
    flash('Please upload a valid Excel file (.xlsx)')
    return redirect(url_for('index'))

@app.route('/preview')
def preview():
    if 'uploaded_file' not in session:
        return redirect(url_for('index'))
    
    return render_template('preview.html', 
                         filename=session['uploaded_file'],
                         row_count=session['row_count'],
                         preview_data=session['preview_data'])

@app.route('/analyze', methods=['POST'])
def analyze():
    if 'file_path' not in session:
        flash('No file to analyze')
        return redirect(url_for('index'))
    
    try:
        df = pd.read_excel(session['file_path'], engine='openpyxl')
        gap_data = []
        
        for _, row in df.iterrows():
            process = str(row.get("Process", "")).strip()
            subprocess = str(row.get("Sub-Process", "")).strip()
            risk = str(row.get("Risk Description", "")).strip()
            control = str(row.get("Control Description", "")).strip()
            
            ai_result = ai_generate_gap_recommendation(process, subprocess, risk, control)
            gap_data.append(ai_result)
        
        # Store report data in session
        report_df = pd.DataFrame(gap_data)
        session['report_data'] = report_df.to_json()
        
        # Clean up uploaded file
        if os.path.exists(session['file_path']):
            os.remove(session['file_path'])
        
        return redirect(url_for('view_report'))
        
    except Exception as e:
        flash(f'Analysis failed: {str(e)}')
        return redirect(url_for('preview'))

@app.route('/report')
def view_report():
    if 'report_data' not in session:
        return redirect(url_for('index'))
    
    report_df = pd.read_json(session['report_data'])
    report_html = report_df.to_html(classes='table table-striped table-hover')
    
    return render_template('report.html', 
                         report_html=report_html,
                         row_count=len(report_df))

@app.route('/download')
def download_report():
    if 'report_data' not in session:
        flash('No report to download')
        return redirect(url_for('index'))
    
    report_df = pd.read_json(session['report_data'])
    excel_data = convert_df_to_excel(report_df)
    
    return send_file(
        BytesIO(excel_data),
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name='AI_Gap_Analysis_Report.xlsx'
    )

@app.route('/reset')  # Change from '/reset' to match the function name
def reset_session():  # Keep the function name as reset_session
    session.clear()
    flash('Session reset. You can upload a new file.')
    return redirect(url_for('index'))

@app.route('/debug/routes')
def list_routes():
    import urllib.parse
    output = []
    for rule in app.url_map.iter_rules():
        methods = ','.join(sorted(rule.methods))
        line = urllib.parse.unquote(f"{rule.endpoint:50s} {rule.rule:40s} {methods}")
        output.append(line)
    
    response = app.response_class(
        '\n'.join(sorted(output)),
        mimetype='text/plain'
    )
    return response

if __name__ == '__main__':
    app.run(debug=True)