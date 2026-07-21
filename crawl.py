import asyncio
import re
import pandas as pd
from playwright.async_api import async_playwright
from tqdm import tqdm

imdb_url = "https://www.imdb.com/chart/top/?ref_=nv_mv_250"
base_url = "https://www.imdb.com"

browser_context_configs = {
    "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "viewport": {"width": 1366, "height": 768},
    "device_scale_factor": 1,
    "is_mobile": False,
    "java_script_enabled": True,
    "locale": "en-US",
    "extra_http_headers": {
        "Accept-Language": "en-US"
    }
}


def log(message):
    print(f"[IMDB Scraper] {message}", flush=True)


def extract_id_from_url(url):
    if not url:
        return ""
    match = re.search(r'/(tt|nm)(\d+)', url)
    if match:
        return match.group(2)
    return ""


def convert_runtime_to_minutes(runtime):
    hours = 0
    minutes = 0
    if "h" in runtime:
        hours = int(runtime.split("h")[0].strip())
        runtime = runtime.split("h")[1]
    if "m" in runtime:
        minutes = int(runtime.replace("m", "").strip())
    return hours * 60 + minutes


async def get_movies_info(url, page):
    await page.goto(url, wait_until="domcontentloaded", timeout=60_000)

    movie_id = extract_id_from_url(url)

    # Title
    title_loc = page.locator('span.hero__primary-text').first
    title = await title_loc.inner_text() if await title_loc.count() else ""

    # Year
    year_loc = page.locator('a[href*="releaseinfo"]').first
    year = await year_loc.inner_text() if await year_loc.count() else ""

    # Parental Guide
    parental_loc = page.locator('a[href*="parentalguide"]').first
    parental_guide = (
        await parental_loc.inner_text()
        if await parental_loc.count()
        else "Not Rated"
    )

    # Runtime
    run_time_loc = page.locator(
        'ul.ipc-inline-list li.ipc-inline-list__item:has-text("h")'
    ).first

    if await run_time_loc.count():
        run_time_value = await run_time_loc.inner_text()
        run_time = convert_runtime_to_minutes(run_time_value)
    else:
        run_time = 0

    # Genres
    genre_list = await page.locator(
        'a span.ipc-chip__text'
    ).all_inner_texts()
    genre = ", ".join(genre_list) if genre_list else ""

    # Directors
    director_loc = page.locator(
        'li:has-text("Director") a[href*="/name/"], '
        'li:has-text("Directors") a[href*="/name/"]'
    )

    directors = []
    for i in range(await director_loc.count()):
        tag = director_loc.nth(i)
        d_name = await tag.inner_text()
        d_href = await tag.get_attribute("href")
        directors.append({
            'id': extract_id_from_url(d_href),
            'name': d_name
        })

    # Writers
    writer_loc = page.locator(
        'li:has-text("Writer") a[href*="/name/"], '
        'li:has-text("Writers") a[href*="/name/"]'
    )

    writers = []
    for i in range(await writer_loc.count()):
        tag = writer_loc.nth(i)
        w_name = await tag.inner_text()
        w_href = await tag.get_attribute("href")
        writers.append({
            'id': extract_id_from_url(w_href),
            'name': w_name
        })

    # Stars
    star_loc = page.locator(
        'li:has-text("Stars") a[href*="/name/"]'
    )

    stars = []
    for i in range(await star_loc.count()):
        tag = star_loc.nth(i)
        s_name = await tag.inner_text()
        s_href = await tag.get_attribute("href")
        stars.append({
            'id': extract_id_from_url(s_href),
            'name': s_name
        })

    # Gross
    gross_loc = page.locator(
        'li:has-text("Gross US & Canada") '
        '.ipc-metadata-list-item__content-container'
    )

    gross_us_canada = (
        await gross_loc.inner_text()
        if await gross_loc.count()
        else "0"
    )

    return {
        'id': movie_id,
        'title': title,
        'year': year,
        'parental_guide': parental_guide,
        'run_time': run_time,
        'genre': genre,
        'directors': directors,
        'writers': writers,
        'stars': stars,
        'gross_us_canada': gross_us_canada
    }


async def get_top_250_movies(page):
    movie_links = []

    list_movies = page.locator("li.ipc-metadata-list-summary-item")
    count_movies = await list_movies.count()

    log(f"Found {count_movies} movies in Top 250 list.")

    for i in range(count_movies):
        item = list_movies.nth(i)
        link_movie = item.locator("a.ipc-lockup-overlay").first
        href = await link_movie.get_attribute("href")

        if href:
            url_movie = f"{base_url}{href.split('?')[0]}"
            movie_links.append(url_movie)

    all_movies_data = []

    log("Starting to scrape movies...")

    for link in tqdm(movie_links, desc="Scraping Progress", unit="movie"):
        try:
            movie_data = await get_movies_info(link, page)
            all_movies_data.append(movie_data)
            await asyncio.sleep(2)

        except Exception as e:
            tqdm.write(f"[Error] Failed for {link}: {e}")
            continue

    log(f"Successfully scraped {len(all_movies_data)} movies.")

    if not all_movies_data:
        log("No data collected to save.")
        return

    log("Saving data to CSV files...")

    # Movies CSV
    df_movies = pd.DataFrame(all_movies_data)
    df_movies_clean = df_movies.drop(
        columns=["directors", "writers", "stars"]
    )
    df_movies_clean.to_csv(
        "movies.csv",
        index=False,
        encoding="utf-8-sig"
    )

    # People CSV
    people = []

    for movie in all_movies_data:
        # Directors
        for d in movie["directors"]:
            people.append({
                "movie_id": movie["id"],
                "movie_title": movie["title"],
                "person_id": d["id"],
                "person_name": d["name"],
                "role": "Director"
            })

        # Writers
        for w in movie["writers"]:
            people.append({
                "movie_id": movie["id"],
                "movie_title": movie["title"],
                "person_id": w["id"],
                "person_name": w["name"],
                "role": "Writer"
            })

        # Stars
        for s in movie["stars"]:
            people.append({
                "movie_id": movie["id"],
                "movie_title": movie["title"],
                "person_id": s["id"],
                "person_name": s["name"],
                "role": "Star"
            })

    df_people = pd.DataFrame(people)
    df_people.to_csv(
        "people.csv",
        index=False,
        encoding="utf-8-sig"
    )

    log("Saved 'movies.csv' and 'people.csv' successfully!")
async def main():
    async with async_playwright() as p:

        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(**browser_context_configs)
        page = await context.new_page()

        log(f"Opening {imdb_url}")
        await page.goto(imdb_url, wait_until="networkidle", timeout=60_000)

 
        
        

        await get_top_250_movies(page)
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())