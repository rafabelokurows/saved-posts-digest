"""Throwaway spike: prove instagrapi sessionid login + saved_medias() works before building the pipeline."""
import os

from dotenv import load_dotenv
from instagrapi import Client

load_dotenv()

sessionid = os.environ["IG_SESSIONID"]

cl = Client()
cl.login_by_sessionid(sessionid)
print("LOGIN OK")

account = cl.account_info()
print(f"LOGGED IN AS: {account.username}")

collections = cl.collections()
print(f"COLLECTIONS: {[(c.name, c.id) for c in collections]}")

all_posts = next((c for c in collections if c.name == "All Posts"), collections[0])
saved = cl.collection_medias(all_posts.id, amount=5)
print(f"SAVED_MEDIAS OK: fetched {len(saved)} item(s)")
for media in saved:
    print(f"- pk={media.pk} code={media.code} user={media.user.username}")
