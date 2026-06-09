import logging, os
from app.config import settings
os.makedirs(settings.log_dir, exist_ok=True)
logging.basicConfig(level=logging.INFO, format='%(asctime)s | %(levelname)s | %(name)s | %(message)s', handlers=[logging.FileHandler(os.path.join(settings.log_dir,'app.log')), logging.StreamHandler()])
logger = logging.getLogger('voiceclone')
