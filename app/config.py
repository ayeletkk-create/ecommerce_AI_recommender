import os
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.environ.get('DATABASE_URL')
SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-secret-key')
MODEL_DIR = os.environ.get('MODEL_DIR', os.path.join(os.path.dirname(os.path.dirname(__file__)), 'models'))
REPORTS_DIR = os.environ.get('REPORTS_DIR', os.path.join(os.path.dirname(os.path.dirname(__file__)), 'data', 'reports'))
