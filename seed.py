import time

from app import get_db, store_meme

SAMPLES = [
    ("s1", "Me pretending I understood anything in the meeting", "https://picsum.photos/seed/m1/600/400", 15234, False),
    ("s2", "My sleep schedule vs my responsibilities", "https://picsum.photos/seed/m2/600/400", 9811, False),
    ("s3", "Monday morning: already tired of existing", "https://picsum.photos/seed/m3/600/400", 22011, False),
    ("s4", "When the group chat goes quiet after your joke", "https://picsum.photos/seed/m4/600/400", 7320, False),
    ("s5", "Adulting is just googling 'how to boil water'", "https://picsum.photos/seed/m5/600/400", 18450, False),
    ("s6", "My brain at 3am replaying every embarrassing moment since 2009", "https://picsum.photos/seed/m6/600/400", 30112, False),
    ("s7", "Expectation vs reality: my productivity", "https://picsum.photos/seed/m7/600/400", 12980, False),
    ("s8", "Nobody: ... Me at 2am: let's reorganize my entire life", "https://picsum.photos/seed/m8/600/400", 8654, False),
    ("s9", "The 'reply all' button is a weapon of mass destruction", "https://picsum.photos/seed/m9/600/400", 25100, False),
    ("s10", "My problems ignoring me until they become emergencies", "https://picsum.photos/seed/m10/600/400", 19870, False),
    ("s11", "The graveyard shift at the funeral home is really quiet", "https://picsum.photos/seed/m11/600/400", 6420, False),
    ("s12", "Small talk with strangers should be illegal", "https://picsum.photos/seed/m12/600/400", 11230, False),
    ("s13", "Production server on a Friday: a horror story in three acts", "https://picsum.photos/seed/m13/600/400", 27340, False),
    ("s14", "When the code works but you have no idea why", "https://picsum.photos/seed/m14/600/400", 21500, False),
    ("s15", "My code after I 'fixed' the bug by deleting the error message", "https://picsum.photos/seed/m15/600/400", 16780, False),
    ("s16", "Hi, I'm Hungry. Hi Hungry, I'm Dad", "https://picsum.photos/seed/m16/600/400", 9900, False),
    ("s17", "Back in my day we walked uphill both ways to restart the router", "https://picsum.photos/seed/m17/600/400", 13200, False),
    ("s18", "Dad at the grill explaining fire to a Weber kettle for 45 minutes", "https://picsum.photos/seed/m18/600/400", 8100, False),
    ("s19", "Wubba lubba dub dub! - me when the CI pipeline finally passes", "https://picsum.photos/seed/m19/600/400", 31000, False),
    ("s20", "Morty watching Rick turn himself into a pickle to avoid family therapy", "https://picsum.photos/seed/m20/600/400", 28700, False),
    ("s21", "Get Schwifty in here, we need to fix the garage door portal", "https://picsum.photos/seed/m21/600/400", 17450, False),
    ("s22", "Adult content warning: this meme contains a mildly suggestive pun", "https://picsum.photos/seed/m22/600/400", 5400, True),
]


SUBREDDITS = ["memes", "dankmemes", "PrequelMemes", "comedyheaven",
             "okbuddyretard", "wholesomememes", "meme", "terriblefacebookmemes"]


def main():
    conn = get_db()
    now = time.time()
    for i, (mid, title, image, score, nsfw) in enumerate(SAMPLES):
        sub = SUBREDDITS[i % len(SUBREDDITS)]
        store_meme(conn, {
            "id": mid,
            "title": title,
            "image": image,
            "url": image,
            "permalink": f"https://www.reddit.com/r/{sub}/",
            "author": "demo_user",
            "subreddit": sub,
            "source_score": score,
            "created_utc": now - (hash(mid) % 48) * 3600,
            "over_18": nsfw,
        })
    conn.close()
    print(f"Seeded {len(SAMPLES)} demo memes into memes.db")


if __name__ == "__main__":
    main()
