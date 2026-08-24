#Importing Dependencies
import os
from flask import Flask, render_template, request, send_file
import pdfplumber
import docx
from werkzeug.utils import secure_filename
import google.generativeai as genai
from fpdf import FPDF
import time
from dotenv import load_dotenv

#Loading API Key & Configuring Generative AI
load_dotenv()
api_key = os.getenv("GOOGLE_API_KEY")
genai.configure(api_key=api_key)
model = genai.GenerativeModel("models/gemini-1.5-pro")

#Flask App Configuration
app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = 'uploads/'
app.config['RESULTS_FOLDER'] = 'results/'
app.config['ALLOWED_EXTENSIONS'] = {'pdf', 'txt', 'docx'}

#Checking Allowed File Extensions
def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']

#Extracting Text from Files
def extract_text_from_file(file_path):
    ext = file_path.rsplit('.', 1)[1].lower()
    if ext == 'pdf':
        with pdfplumber.open(file_path) as pdf:
            text = ''.join([page.extract_text() for page in pdf.pages])
        return text
    elif ext == 'docx':
        doc = docx.Document(file_path)
        text = ' '.join([para.text for para in doc.paragraphs])
        return text
    elif ext == 'txt':
        with open(file_path, 'r') as file:
            return file.read()
    return None

#Generating MCQs Using AI
def Question_mcqs_generator(input_text, num_questions, difficulty="mixed"):
    if difficulty == "mixed":
        # Distribute questions roughly evenly across difficulties
        easy_q = num_questions // 3
        medium_q = num_questions // 3
        hard_q = num_questions - easy_q - medium_q
        prompt = f"""
        You are an AI assistant helping the user generate multiple-choice questions (MCQs) based on the following text:
        '{input_text}'
        Please generate {num_questions} MCQs from the text with:
        - {easy_q} easy difficulty questions
        - {medium_q} medium difficulty questions
        - {hard_q} hard difficulty questions
        Each question should have:
        - A clear question
        - Four answer options (labeled A, B, C, D)
        - The correct answer clearly indicated
        - The difficulty level of the question
        Format:
        ## MCQ
        Question: [question]
        A) [option A]
        B) [option B]
        C) [option C]
        D) [option D]
        Correct Answer: [correct option]
        Difficulty: [difficulty level]
        """
    else:
        prompt = f"""
        You are an AI assistant helping the user generate multiple-choice questions (MCQs) based on the following text:
        '{input_text}'
        Please generate {num_questions} MCQs from the text with all questions at {difficulty} difficulty level.
        Each question should have:
        - A clear question
        - Four answer options (labeled A, B, C, D)
        - The correct answer clearly indicated
        - The difficulty level of the question
        Format:
        ## MCQ
        Question: [question]
        A) [option A]
        B) [option B]
        C) [option C]
        D) [option D]
        Correct Answer: [correct option]
        Difficulty: [difficulty level]
        """
    response = model.generate_content(prompt).text.strip()
    return response

#Saves generated MCQs to a text file
def save_mcqs_to_file(mcqs, filename):
    results_path = os.path.join(app.config['RESULTS_FOLDER'], filename)
    with open(results_path, 'w') as f:
        f.write(mcqs)
    return results_path

#Saves MCQs as a PDF file.
def create_pdf(mcqs, filename):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Arial", size=12)

    for mcq in mcqs.split("## MCQ"):
        if mcq.strip():
            pdf.multi_cell(0, 10, mcq.strip())
            pdf.ln(5)

    pdf_path = os.path.join(app.config['RESULTS_FOLDER'], filename)
    pdf.output(pdf_path)
    return pdf_path

#Home Page
@app.route('/')
def index():
    return render_template('index.html')

#Generating MCQs
@app.route('/generate', methods=['POST'])
def generate_mcqs():
    try:
        # Check if either a file is uploaded or text is provided
        if 'file' not in request.files and 'text' not in request.form:
            return "No input provided"
        
        original_name = "File"
        text = ""
        
        # Check if a file is uploaded
        if 'file' in request.files:
            file = request.files['file']
            if file and file.filename != '' and allowed_file(file.filename):
                filename = secure_filename(file.filename)
                original_name = os.path.splitext(secure_filename(file.filename))[0]
                file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                file.save(file_path)
                text = extract_text_from_file(file_path)
        
        # If no file is uploaded, check if text is provided in the textarea
        if not text and 'text' in request.form:
            text = request.form['text']

        if text:
            total_questions = int(request.form['total_questions'])
            difficulty = request.form.get('difficulty', 'mixed')
            
            try:
                mcqs = Question_mcqs_generator(text, total_questions, difficulty)
            except Exception as e:
                if "ResourceExhausted" in str(e) or "429" in str(e):
                    return render_template('results.html', 
                                        error_message="We're currently experiencing high demand. Please try again later or check your Gemini API quota.",
                                        original_text=text,
                                        current_difficulty=difficulty)
                else:
                    return render_template('results.html', 
                                        error_message="An error occurred while generating questions. Please try again.",
                                        original_text=text,
                                        current_difficulty=difficulty)

            processed_mcqs = []
            for mcq in mcqs.split("## MCQ"):
                if not mcq.strip():
                    continue
                try:
                    question_parts = mcq.split('A)')
                    question = question_parts[0].strip() if len(question_parts) > 0 else "No question"
                    
                    options = []
                    if len(question_parts) > 1:
                        options_text = question_parts[1]
                        options = [
                            options_text.split('B)')[0].strip() if 'B)' in options_text else "",
                            options_text.split('B)')[1].split('C)')[0].strip() if 'B)' in options_text and 'C)' in options_text else "",
                            options_text.split('C)')[1].split('D)')[0].strip() if 'C)' in options_text and 'D)' in options_text else "",
                            options_text.split('D)')[1].split('Correct Answer:')[0].strip() if 'D)' in options_text and 'Correct Answer:' in options_text else ""
                        ]
                    
                    correct_answer = mcq.split('Correct Answer:')[1].split()[0].strip() if 'Correct Answer:' in mcq else "N/A"
                    difficulty = mcq.split('Difficulty:')[1].strip() if 'Difficulty:' in mcq else "Unknown"
                    
                    processed_mcqs.append({
                        'question': question,
                        'options': options,
                        'correct_answer': correct_answer,
                        'difficulty': difficulty,
                        'raw_text': mcq.strip()
                    })
                except Exception as e:
                    print(f"Error processing MCQ: {e}")
                    continue
            
            timestamp = int(time.time())
            txt_filename = f"{original_name}_generated_mcqs_{timestamp}.txt"
            pdf_filename = f"{original_name}_generated_mcqs_{timestamp}.pdf"
            save_mcqs_to_file(mcqs, txt_filename)
            create_pdf(mcqs, pdf_filename)

            return render_template('results.html', 
                                mcqs=processed_mcqs, 
                                txt_filename=txt_filename, 
                                pdf_filename=pdf_filename,
                                original_text=text,
                                current_difficulty=difficulty)
        
        return "Invalid input"
    
    except Exception as e:
        return render_template('results.html', 
                            error_message="An unexpected error occurred. Please try again.",
                            original_text=text if 'text' in locals() else "",
                            current_difficulty=request.form.get('difficulty', 'mixed'))
#Downloading Files
@app.route('/download/<filename>')
def download_file(filename):
    file_path = os.path.join(app.config['RESULTS_FOLDER'], filename)
    return send_file(file_path, as_attachment=True)

if __name__ == "__main__":
    if not os.path.exists(app.config['UPLOAD_FOLDER']):
        os.makedirs(app.config['UPLOAD_FOLDER'])
    if not os.path.exists(app.config['RESULTS_FOLDER']):
        os.makedirs(app.config['RESULTS_FOLDER'])
    app.run(debug=True)
