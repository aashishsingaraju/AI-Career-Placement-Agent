"""Industry skills taxonomy, job-role profiles and learning resources.

This knowledge base lets the agents normalise skill names ("ReactJS" ->
"React"), extract skills from free text, score role fit and attach real
learning links to the roadmap (so links are never hallucinated by the LLM).
"""
from __future__ import annotations

import re
from functools import lru_cache
from urllib.parse import quote_plus

# canonical name -> category + aliases (lower-case)
SKILLS: dict[str, dict] = {
    # Programming languages
    "Python": {"cat": "Programming", "aliases": ["python", "python3"]},
    "Java": {"cat": "Programming", "aliases": ["java", "core java", "java 8", "java 17"]},
    "C++": {"cat": "Programming", "aliases": ["c++", "cpp"]},
    "C": {"cat": "Programming", "aliases": ["c programming", "c language", "c/c++", "ansi c"]},
    "JavaScript": {"cat": "Programming", "aliases": ["javascript", "js", "es6", "ecmascript"]},
    "TypeScript": {"cat": "Programming", "aliases": ["typescript", "ts"]},
    "Go": {"cat": "Programming", "aliases": ["golang"]},
    "Kotlin": {"cat": "Programming", "aliases": ["kotlin"]},
    "Swift": {"cat": "Programming", "aliases": ["swift", "swiftui"]},
    "R": {"cat": "Programming", "aliases": ["r programming", "r language", "rstudio"]},
    "SQL": {"cat": "Programming", "aliases": ["sql", "pl/sql", "t-sql", "sql queries"]},
    "Bash": {"cat": "Programming", "aliases": ["bash", "shell scripting", "shell script"]},
    "Rust": {"cat": "Programming", "aliases": ["rust"]},
    "PHP": {"cat": "Programming", "aliases": ["php", "laravel"]},
    "C#": {"cat": "Programming", "aliases": ["c#", ".net", "asp.net", "dotnet"]},
    # Web
    "HTML": {"cat": "Web", "aliases": ["html", "html5"]},
    "CSS": {"cat": "Web", "aliases": ["css", "css3", "sass", "scss"]},
    "React": {"cat": "Web", "aliases": ["react", "react.js", "reactjs", "redux"]},
    "Angular": {"cat": "Web", "aliases": ["angular", "angularjs"]},
    "Vue.js": {"cat": "Web", "aliases": ["vue", "vue.js", "vuejs"]},
    "Node.js": {"cat": "Web", "aliases": ["node.js", "nodejs", "node js"]},
    "Express.js": {"cat": "Web", "aliases": ["express.js", "expressjs", "express js"]},
    "Django": {"cat": "Web", "aliases": ["django", "django rest framework", "drf"]},
    "Flask": {"cat": "Web", "aliases": ["flask"]},
    "FastAPI": {"cat": "Web", "aliases": ["fastapi", "fast api"]},
    "Spring Boot": {"cat": "Web", "aliases": ["spring boot", "springboot", "spring framework", "spring mvc"]},
    "REST APIs": {"cat": "Web", "aliases": ["rest api", "rest apis", "restful", "restful api", "api development"]},
    "GraphQL": {"cat": "Web", "aliases": ["graphql"]},
    "Next.js": {"cat": "Web", "aliases": ["next.js", "nextjs"]},
    "Tailwind CSS": {"cat": "Web", "aliases": ["tailwind", "tailwind css", "tailwindcss"]},
    # Data / AI
    "Machine Learning": {"cat": "AI/ML", "aliases": ["machine learning", "ml", "supervised learning", "unsupervised learning"]},
    "Deep Learning": {"cat": "AI/ML", "aliases": ["deep learning", "neural networks", "neural network", "cnn", "rnn", "lstm"]},
    "NLP": {"cat": "AI/ML", "aliases": ["nlp", "natural language processing", "text classification", "sentiment analysis"]},
    "Computer Vision": {"cat": "AI/ML", "aliases": ["computer vision", "image processing", "object detection", "yolo", "image classification"]},
    "TensorFlow": {"cat": "AI/ML", "aliases": ["tensorflow", "tf2"]},
    "PyTorch": {"cat": "AI/ML", "aliases": ["pytorch", "torch"]},
    "Keras": {"cat": "AI/ML", "aliases": ["keras"]},
    "Scikit-learn": {"cat": "AI/ML", "aliases": ["scikit-learn", "sklearn", "scikit learn"]},
    "Pandas": {"cat": "Data", "aliases": ["pandas"]},
    "NumPy": {"cat": "Data", "aliases": ["numpy"]},
    "Matplotlib": {"cat": "Data", "aliases": ["matplotlib", "seaborn", "plotly"]},
    "Statistics": {"cat": "Data", "aliases": ["statistics", "probability", "hypothesis testing", "statistical analysis"]},
    "Data Analysis": {"cat": "Data", "aliases": ["data analysis", "data analytics", "exploratory data analysis", "eda", "data cleaning"]},
    "Data Visualization": {"cat": "Data", "aliases": ["data visualization", "data visualisation", "dashboards", "dashboard"]},
    "Power BI": {"cat": "Data", "aliases": ["power bi", "powerbi"]},
    "Tableau": {"cat": "Data", "aliases": ["tableau"]},
    "Excel": {"cat": "Data", "aliases": ["excel", "ms excel", "microsoft excel", "advanced excel"]},
    "LLMs": {"cat": "AI/ML", "aliases": ["llm", "llms", "large language model", "large language models", "gpt", "gemini api", "openai api"]},
    "Generative AI": {"cat": "AI/ML", "aliases": ["generative ai", "genai", "gen ai", "agentic ai", "ai agents"]},
    "LangChain": {"cat": "AI/ML", "aliases": ["langchain"]},
    "LangGraph": {"cat": "AI/ML", "aliases": ["langgraph"]},
    "Hugging Face Transformers": {"cat": "AI/ML", "aliases": ["hugging face", "huggingface", "transformers", "bert"]},
    "RAG": {"cat": "AI/ML", "aliases": ["rag", "retrieval augmented generation", "retrieval-augmented generation"]},
    "Prompt Engineering": {"cat": "AI/ML", "aliases": ["prompt engineering", "prompting"]},
    "MLOps": {"cat": "AI/ML", "aliases": ["mlops", "mlflow", "model deployment", "kubeflow"]},
    "OpenCV": {"cat": "AI/ML", "aliases": ["opencv", "cv2"]},
    "Apache Spark": {"cat": "Data", "aliases": ["spark", "apache spark", "pyspark", "hadoop", "big data"]},
    "Feature Engineering": {"cat": "AI/ML", "aliases": ["feature engineering", "feature selection"]},
    "Vector Databases": {"cat": "AI/ML", "aliases": ["vector database", "vector databases", "faiss", "pinecone", "chromadb", "chroma", "milvus", "weaviate"]},
    # Databases
    "MySQL": {"cat": "Database", "aliases": ["mysql"]},
    "PostgreSQL": {"cat": "Database", "aliases": ["postgresql", "postgres"]},
    "MongoDB": {"cat": "Database", "aliases": ["mongodb", "mongo db", "mongoose"]},
    "Redis": {"cat": "Database", "aliases": ["redis"]},
    "Firebase": {"cat": "Database", "aliases": ["firebase", "firestore"]},
    # Cloud / DevOps
    "AWS": {"cat": "Cloud/DevOps", "aliases": ["aws", "amazon web services", "ec2", "s3", "aws lambda"]},
    "Azure": {"cat": "Cloud/DevOps", "aliases": ["azure", "microsoft azure"]},
    "GCP": {"cat": "Cloud/DevOps", "aliases": ["gcp", "google cloud", "google cloud platform"]},
    "Docker": {"cat": "Cloud/DevOps", "aliases": ["docker", "containerization"]},
    "Kubernetes": {"cat": "Cloud/DevOps", "aliases": ["kubernetes", "k8s"]},
    "CI/CD": {"cat": "Cloud/DevOps", "aliases": ["ci/cd", "ci cd", "jenkins", "github actions", "continuous integration"]},
    "Linux": {"cat": "Cloud/DevOps", "aliases": ["linux", "ubuntu", "unix"]},
    "Git": {"cat": "Cloud/DevOps", "aliases": ["git", "github", "gitlab", "version control"]},
    "Terraform": {"cat": "Cloud/DevOps", "aliases": ["terraform", "infrastructure as code"]},
    "Microservices": {"cat": "Cloud/DevOps", "aliases": ["microservices", "microservice"]},
    # CS fundamentals
    "Data Structures & Algorithms": {"cat": "CS Fundamentals", "aliases": ["data structures", "algorithms", "dsa", "data structures and algorithms", "leetcode", "competitive programming"]},
    "OOP": {"cat": "CS Fundamentals", "aliases": ["oop", "oops", "object oriented programming", "object-oriented programming", "object oriented"]},
    "DBMS": {"cat": "CS Fundamentals", "aliases": ["dbms", "database management systems", "database management", "normalization"]},
    "Operating Systems": {"cat": "CS Fundamentals", "aliases": ["operating systems", "operating system"]},
    "Computer Networks": {"cat": "CS Fundamentals", "aliases": ["computer networks", "computer networking", "networking", "tcp/ip"]},
    "System Design": {"cat": "CS Fundamentals", "aliases": ["system design", "low level design", "high level design", "lld", "hld", "scalable systems"]},
    # Testing
    "Unit Testing": {"cat": "Testing", "aliases": ["unit testing", "pytest", "junit", "unittest", "test automation", "tdd"]},
    "Selenium": {"cat": "Testing", "aliases": ["selenium", "cypress", "playwright"]},
    "Manual Testing": {"cat": "Testing", "aliases": ["manual testing", "test cases", "software testing", "qa testing"]},
    # Mobile
    "Android": {"cat": "Mobile", "aliases": ["android", "android studio", "jetpack compose"]},
    "Flutter": {"cat": "Mobile", "aliases": ["flutter", "dart"]},
    "React Native": {"cat": "Mobile", "aliases": ["react native"]},
    # Security
    "Cybersecurity": {"cat": "Security", "aliases": ["cybersecurity", "cyber security", "information security", "siem", "soc"]},
    "Network Security": {"cat": "Security", "aliases": ["network security", "firewalls", "wireshark", "ids/ips"]},
    "Ethical Hacking": {"cat": "Security", "aliases": ["ethical hacking", "penetration testing", "pentesting", "burp suite", "metasploit", "owasp"]},
    # Process / tools
    "Agile": {"cat": "Process", "aliases": ["agile", "scrum", "kanban"]},
    "Jira": {"cat": "Process", "aliases": ["jira"]},
    "Figma": {"cat": "Process", "aliases": ["figma", "ui/ux", "wireframing"]},
    # Soft skills
    "Communication": {"cat": "Soft Skills", "aliases": ["communication", "communication skills", "presentation skills"]},
    "Teamwork": {"cat": "Soft Skills", "aliases": ["teamwork", "team player", "collaboration"]},
    "Leadership": {"cat": "Soft Skills", "aliases": ["leadership", "team lead", "led a team"]},
    "Problem Solving": {"cat": "Soft Skills", "aliases": ["problem solving", "problem-solving", "analytical skills"]},
}

# Role profiles. "A|B" means any one of the options satisfies the requirement.
ROLES: dict[str, dict] = {
    "Software Development Engineer": {
        "description": "Builds and maintains software products; product companies test DSA and CS fundamentals heavily.",
        "required": ["Data Structures & Algorithms", "OOP", "Java|C++|Python", "DBMS", "SQL", "Operating Systems", "Computer Networks", "Git"],
        "preferred": ["System Design", "REST APIs", "Linux", "Unit Testing"],
        "search": "software engineer fresher",
        "roadmap": "https://roadmap.sh/computer-science",
    },
    "Machine Learning Engineer": {
        "description": "Designs, trains and deploys ML models into production systems.",
        "required": ["Python", "Machine Learning", "Deep Learning", "Scikit-learn", "Pandas", "NumPy", "Statistics", "PyTorch|TensorFlow", "SQL", "Git"],
        "preferred": ["MLOps", "Docker", "AWS|GCP|Azure", "Feature Engineering", "FastAPI|Flask"],
        "search": "machine learning engineer",
        "roadmap": "https://roadmap.sh/machine-learning",
    },
    "Data Scientist": {
        "description": "Uses statistics and ML to extract insights and build predictive models from data.",
        "required": ["Python", "Statistics", "Machine Learning", "Pandas", "NumPy", "SQL", "Data Visualization", "Scikit-learn"],
        "preferred": ["Deep Learning", "Tableau|Power BI", "Apache Spark", "Feature Engineering", "NLP"],
        "search": "data scientist",
        "roadmap": "https://roadmap.sh/ai-data-scientist",
    },
    "Data Analyst": {
        "description": "Cleans, analyses and visualises business data to support decisions.",
        "required": ["SQL", "Excel", "Data Analysis", "Data Visualization", "Power BI|Tableau", "Statistics", "Python|R"],
        "preferred": ["Pandas", "Communication", "MySQL|PostgreSQL"],
        "search": "data analyst",
        "roadmap": "https://roadmap.sh/data-analyst",
    },
    "AI / GenAI Engineer": {
        "description": "Builds LLM-powered applications: RAG pipelines, agents, prompt workflows.",
        "required": ["Python", "LLMs", "Generative AI", "Prompt Engineering", "RAG", "LangChain|LangGraph", "Vector Databases", "REST APIs"],
        "preferred": ["Hugging Face Transformers", "NLP", "FastAPI", "Docker", "Deep Learning", "MLOps"],
        "search": "generative ai engineer",
        "roadmap": "https://roadmap.sh/ai-engineer",
    },
    "Backend Developer": {
        "description": "Builds server-side APIs, databases and business logic.",
        "required": ["Java|Python|Node.js|Go", "REST APIs", "SQL", "DBMS", "Git", "Django|Flask|FastAPI|Spring Boot|Express.js", "OOP", "Data Structures & Algorithms"],
        "preferred": ["Docker", "Microservices", "Redis", "MongoDB", "AWS", "System Design", "Unit Testing"],
        "search": "backend developer",
        "roadmap": "https://roadmap.sh/backend",
    },
    "Frontend Developer": {
        "description": "Builds responsive, accessible user interfaces for web applications.",
        "required": ["HTML", "CSS", "JavaScript", "React|Angular|Vue.js", "Git", "REST APIs"],
        "preferred": ["TypeScript", "Next.js", "Tailwind CSS", "Figma", "Unit Testing"],
        "search": "frontend developer",
        "roadmap": "https://roadmap.sh/frontend",
    },
    "Full Stack Developer": {
        "description": "Works across frontend, backend and databases to ship complete features.",
        "required": ["HTML", "CSS", "JavaScript", "React|Angular|Vue.js", "Node.js|Django|Flask|Spring Boot", "SQL|MongoDB", "REST APIs", "Git"],
        "preferred": ["TypeScript", "Docker", "AWS", "Next.js", "System Design"],
        "search": "full stack developer",
        "roadmap": "https://roadmap.sh/full-stack",
    },
    "DevOps / Cloud Engineer": {
        "description": "Automates build, deployment and infrastructure on cloud platforms.",
        "required": ["Linux", "Bash", "Git", "Docker", "Kubernetes", "CI/CD", "AWS|Azure|GCP", "Computer Networks"],
        "preferred": ["Terraform", "Python", "Microservices", "Operating Systems"],
        "search": "devops engineer",
        "roadmap": "https://roadmap.sh/devops",
    },
    "Android Developer": {
        "description": "Builds native or cross-platform mobile applications.",
        "required": ["Kotlin|Java", "Android", "OOP", "Git", "REST APIs", "Data Structures & Algorithms"],
        "preferred": ["Firebase", "Flutter", "SQL", "Unit Testing"],
        "search": "android developer",
        "roadmap": "https://roadmap.sh/android",
    },
    "Cybersecurity Analyst": {
        "description": "Monitors, detects and responds to security threats.",
        "required": ["Cybersecurity", "Network Security", "Computer Networks", "Linux", "Operating Systems"],
        "preferred": ["Python", "Bash", "Ethical Hacking", "AWS|Azure"],
        "search": "cyber security analyst",
        "roadmap": "https://roadmap.sh/cyber-security",
    },
    "QA / Test Engineer": {
        "description": "Ensures software quality through manual and automated testing.",
        "required": ["Manual Testing", "Unit Testing", "Selenium", "SQL", "Java|Python", "Git"],
        "preferred": ["Agile", "Jira", "CI/CD", "REST APIs"],
        "search": "qa test engineer",
        "roadmap": "https://roadmap.sh/qa",
    },
}

# Curated free learning resources (real, stable links).
RESOURCES: dict[str, list[tuple[str, str]]] = {
    "Python": [("Official Python Tutorial", "https://docs.python.org/3/tutorial/")],
    "Java": [("dev.java - Learn Java", "https://dev.java/learn/")],
    "C++": [("LearnCpp.com", "https://www.learncpp.com/")],
    "JavaScript": [("MDN JavaScript Guide", "https://developer.mozilla.org/en-US/docs/Web/JavaScript/Guide")],
    "TypeScript": [("TypeScript Handbook", "https://www.typescriptlang.org/docs/handbook/intro.html")],
    "HTML": [("MDN HTML", "https://developer.mozilla.org/en-US/docs/Web/HTML")],
    "CSS": [("MDN CSS", "https://developer.mozilla.org/en-US/docs/Web/CSS")],
    "React": [("React - Learn", "https://react.dev/learn")],
    "Node.js": [("Node.js - Learn", "https://nodejs.org/en/learn")],
    "Django": [("Django Tutorial", "https://docs.djangoproject.com/en/stable/intro/tutorial01/")],
    "Flask": [("Flask Tutorial", "https://flask.palletsprojects.com/en/stable/tutorial/")],
    "FastAPI": [("FastAPI Tutorial", "https://fastapi.tiangolo.com/tutorial/")],
    "SQL": [("SQLBolt interactive lessons", "https://sqlbolt.com/")],
    "PostgreSQL": [("PostgreSQL Tutorial", "https://www.postgresql.org/docs/current/tutorial.html")],
    "MongoDB": [("MongoDB University", "https://learn.mongodb.com/")],
    "Git": [("Pro Git book", "https://git-scm.com/book/en/v2")],
    "Docker": [("Docker - Get started", "https://docs.docker.com/get-started/")],
    "Kubernetes": [("Kubernetes Basics", "https://kubernetes.io/docs/tutorials/kubernetes-basics/")],
    "Linux": [("Linux Journey", "https://linuxjourney.com/")],
    "AWS": [("AWS Skill Builder", "https://skillbuilder.aws/")],
    "CI/CD": [("GitHub Actions docs", "https://docs.github.com/en/actions")],
    "Machine Learning": [("Google ML Crash Course", "https://developers.google.com/machine-learning/crash-course")],
    "Deep Learning": [("Dive into Deep Learning (free book)", "https://d2l.ai/")],
    "PyTorch": [("PyTorch Tutorials", "https://pytorch.org/tutorials/")],
    "TensorFlow": [("TensorFlow Tutorials", "https://www.tensorflow.org/tutorials")],
    "Scikit-learn": [("scikit-learn Tutorials", "https://scikit-learn.org/stable/tutorial/index.html")],
    "Pandas": [("pandas Getting Started", "https://pandas.pydata.org/docs/getting_started/intro_tutorials/index.html")],
    "NumPy": [("NumPy - Learn", "https://numpy.org/learn/")],
    "NLP": [("Hugging Face LLM/NLP Course", "https://huggingface.co/learn/llm-course")],
    "Hugging Face Transformers": [("Transformers docs", "https://huggingface.co/docs/transformers/index")],
    "LangChain": [("LangChain docs", "https://python.langchain.com/docs/introduction/")],
    "LangGraph": [("LangGraph docs", "https://langchain-ai.github.io/langgraph/")],
    "RAG": [("LangChain RAG tutorial", "https://python.langchain.com/docs/tutorials/rag/")],
    "Prompt Engineering": [("Prompt Engineering Guide", "https://www.promptingguide.ai/")],
    "Generative AI": [("DeepLearning.AI short courses", "https://www.deeplearning.ai/short-courses/")],
    "LLMs": [("Gemini API docs", "https://ai.google.dev/gemini-api/docs")],
    "Statistics": [("Khan Academy Statistics", "https://www.khanacademy.org/math/statistics-probability")],
    "Power BI": [("Microsoft Learn - Power BI", "https://learn.microsoft.com/en-us/training/powerplatform/power-bi")],
    "Data Structures & Algorithms": [("NeetCode Roadmap", "https://neetcode.io/roadmap"), ("CP-Algorithms", "https://cp-algorithms.com/")],
    "System Design": [("System Design Primer", "https://github.com/donnemartin/system-design-primer")],
    "Operating Systems": [("OSTEP (free OS book)", "https://pages.cs.wisc.edu/~remzi/OSTEP/")],
    "DBMS": [("CMU Intro to Database Systems", "https://15445.courses.cs.cmu.edu/")],
    "REST APIs": [("RESTful API tutorial", "https://restfulapi.net/")],
    "Apache Spark": [("Spark Quick Start", "https://spark.apache.org/docs/latest/quick-start.html")],
    "Flutter": [("Flutter - Get started", "https://docs.flutter.dev/get-started")],
    "Kotlin": [("Kotlin - Getting started", "https://kotlinlang.org/docs/getting-started.html")],
    "Android": [("Android Developers courses", "https://developer.android.com/courses")],
    "Cybersecurity": [("TryHackMe", "https://tryhackme.com/")],
    "Selenium": [("Selenium docs", "https://www.selenium.dev/documentation/")],
}

# Topics used by the rule-based roadmap planner.
TOPICS: dict[str, list[str]] = {
    "Python": ["Syntax, data types, control flow", "Functions, modules, OOP in Python", "File I/O, exceptions, virtual envs"],
    "Data Structures & Algorithms": ["Arrays, strings, hashing, two pointers", "Linked lists, stacks, queues, trees", "Graphs, DP, greedy; 2 LeetCode problems/day"],
    "OOP": ["Classes, objects, encapsulation", "Inheritance, polymorphism, abstraction", "SOLID principles & design patterns"],
    "DBMS": ["ER model, keys, normalization", "Transactions, ACID, concurrency", "Indexing and query optimisation"],
    "SQL": ["SELECT, WHERE, ORDER BY, GROUP BY", "JOINs, subqueries, CTEs", "Window functions; 30 practice queries"],
    "Operating Systems": ["Processes, threads, scheduling", "Synchronisation, deadlocks", "Memory management, paging, virtual memory"],
    "Computer Networks": ["OSI & TCP/IP models", "HTTP/HTTPS, DNS, TCP vs UDP", "IP addressing, subnetting, routing basics"],
    "Machine Learning": ["Regression, classification, metrics", "Trees, ensembles, SVM, clustering", "Cross-validation, bias/variance, tuning"],
    "Deep Learning": ["Perceptrons, backprop, optimisers", "CNNs for images", "RNNs/Transformers for sequences"],
    "Statistics": ["Descriptive stats, distributions", "Probability, Bayes theorem", "Hypothesis testing, confidence intervals"],
    "Git": ["init/add/commit/branch/merge", "GitHub PRs, rebasing, resolving conflicts", "Write good READMEs for your projects"],
    "Docker": ["Images, containers, Dockerfile", "Volumes, networks, docker compose", "Containerise one of your projects"],
    "REST APIs": ["HTTP methods, status codes, JSON", "Designing resources & versioning", "Auth (JWT), pagination, testing with Postman"],
    "System Design": ["Scalability, load balancing, caching", "Databases: SQL vs NoSQL, sharding", "Design URL shortener / chat app"],
    "React": ["Components, props, state", "Hooks, effects, forms", "Routing, data fetching, deploy an app"],
    "JavaScript": ["Types, functions, closures", "DOM, events, fetch/async-await", "ES6+ features, modules"],
    "LLMs": ["How LLMs work: tokens, context, sampling", "Calling the Gemini API, structured output", "Evaluation & safety basics"],
    "RAG": ["Chunking & embeddings", "Vector search with FAISS", "Build a PDF Q&A RAG app"],
    "Generative AI": ["GenAI landscape & use cases", "Agents & tool calling", "Build an agentic mini project"],
    "Kubernetes": ["Pods, deployments, services", "ConfigMaps, secrets, ingress", "Deploy a containerised app on minikube"],
    "AWS": ["IAM, EC2, S3 basics", "RDS, Lambda, API Gateway", "Deploy a project on AWS free tier"],
    "Power BI": ["Importing & cleaning data (Power Query)", "Data modelling & DAX basics", "Build an interactive dashboard"],
    "Excel": ["Formulas, lookups (XLOOKUP)", "Pivot tables & charts", "Build a sales analysis workbook"],
}


def _alias_map() -> dict[str, str]:
    mapping: dict[str, str] = {}
    for name, info in SKILLS.items():
        mapping[name.lower()] = name
        for alias in info["aliases"]:
            mapping.setdefault(alias.lower(), name)
    return mapping


ALIAS_TO_SKILL = _alias_map()


@lru_cache(maxsize=1)
def _patterns() -> list[tuple[str, re.Pattern]]:
    pats = []
    for alias, name in ALIAS_TO_SKILL.items():
        pat = re.compile(r"(?<![a-z0-9+#.])" + re.escape(alias) + r"(?![a-z0-9+#])")
        pats.append((name, pat))
    return pats


def extract_skills(text: str) -> list[str]:
    """Return canonical skills found in text, ordered by first occurrence."""
    low = (text or "").lower()
    found: dict[str, int] = {}
    for name, pat in _patterns():
        m = pat.search(low)
        if m and (name not in found or m.start() < found[name]):
            found[name] = m.start()
    return sorted(found, key=found.get)


def normalize_skill(skill: str) -> str:
    s = (skill or "").strip()
    if not s:
        return s
    if s.lower() in ALIAS_TO_SKILL:
        return ALIAS_TO_SKILL[s.lower()]
    hits = extract_skills(s)
    if len(hits) == 1:
        return hits[0]
    return s[:1].upper() + s[1:]


def normalize_skills(skills: list[str]) -> list[str]:
    seen, out = set(), []
    for s in skills:
        n = normalize_skill(s)
        if n and n.lower() not in seen:
            seen.add(n.lower())
            out.append(n)
    return out


def skill_category(skill: str) -> str:
    return SKILLS.get(skill, {}).get("cat", "Other")


def requirement_options(req: str) -> list[str]:
    return [r.strip() for r in req.split("|")]


def requirement_label(req: str) -> str:
    return " / ".join(requirement_options(req))


def requirement_met(req: str, skills: set[str]) -> bool:
    low = {s.lower() for s in skills}
    return any(opt.lower() in low for opt in requirement_options(req))


def resources_for(skill: str) -> list[dict]:
    items = [{"title": t, "url": u} for t, u in RESOURCES.get(skill, [])]
    q = quote_plus(f"{skill} full course for beginners")
    items.append({"title": f"YouTube: {skill} courses", "url": f"https://www.youtube.com/results?search_query={q}"})
    return items


def topics_for(skill: str) -> list[str]:
    return TOPICS.get(
        skill,
        [f"{skill}: fundamentals and setup", f"{skill}: core concepts with hands-on exercises", f"{skill}: build a small project and push to GitHub"],
    )
