"""Shared production settings; keep one process for the in-process job lock."""
import os
bind = '0.0.0.0:' + os.environ.get('PORT', '5000')
workers = 1
worker_class = 'gthread'
threads = 4
timeout = 600
accesslog = '-'
errorlog = '-'
preload_app = False
