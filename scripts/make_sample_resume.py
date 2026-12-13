"""Generate a fictional sample resume PDF for demos and tests.

Usage:  python scripts/make_sample_resume.py   ->  samples/sample_resume.pdf
"""
import textwrap
from pathlib import Path

import pymupdf as fitz  # PyMuPDF

RESUME = """ARJUN MEHTA
arjun.mehta.demo@example.com | +91 98765 43210 | linkedin.com/in/arjun-mehta-demo | github.com/arjun-mehta-demo

SUMMARY
Third-year B.Tech CSE (AI & ML) student passionate about building machine learning and generative AI applications.

EDUCATION
B.Tech in Computer Science and Engineering (AI & ML)
Demo Institute of Technology, 2023 - 2027 | CGPA: 8.6/10
Class XII (CBSE) - Demo Public School, 2023 | 92%

TECHNICAL SKILLS
Languages: Python, C, Java, SQL
ML / AI: Machine Learning, Scikit-learn, Pandas, NumPy, Matplotlib, TensorFlow, NLP
Web & Tools: Flask, HTML, CSS, Git, GitHub, MySQL, Linux
Concepts: Data Structures, OOP, DBMS

PROJECTS
Fake News Detection System
- Built an NLP pipeline with TF-IDF and Logistic Regression in Scikit-learn achieving 93% accuracy on 40k articles.
- Deployed the model as a Flask REST API and created a simple HTML/CSS front end.
Student Performance Predictor
- Developed a regression model with Pandas and Scikit-learn to predict exam scores; reduced error by 18% using feature selection.
- Visualised insights with Matplotlib dashboards for 500+ student records.
Smart Attendance using Face Recognition
- Implemented a CNN-based face recognition system in TensorFlow and OpenCV for classroom attendance.

INTERNSHIPS
Machine Learning Intern - Demo Analytics Pvt Ltd (May 2026 - Jul 2026)
- Cleaned and analysed sales data with Pandas and SQL; automated weekly reports saving 6 hours per week.

CERTIFICATIONS
Machine Learning Specialization (online course)
Python for Data Science (online course)

ACHIEVEMENTS
Finalist, college-level hackathon 2025 (team of 4)
Solved 250+ problems on LeetCode
"""


def build_pdf(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)  # A4
    y = 50
    lines = []
    for raw in RESUME.splitlines():
        wrapped = textwrap.wrap(raw, 100, subsequent_indent="  ") if len(raw) > 100 else [raw]
        lines.extend(wrapped or [""])
    for line in lines:
        is_heading = line.isupper() and line.strip()
        size = 15 if y == 50 else 11.5 if is_heading else 9.8
        font = "hebo" if is_heading else "helv"
        if line.strip():
            page.insert_text((50, y), line, fontsize=size, fontname=font)
        y += size + (6 if is_heading else 4) if line.strip() else 6
    doc.save(path)
    doc.close()
    return path


if __name__ == "__main__":
    out = build_pdf(Path(__file__).resolve().parent.parent / "samples" / "sample_resume.pdf")
    print(f"Wrote {out}")
