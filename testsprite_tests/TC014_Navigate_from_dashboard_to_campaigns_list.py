import asyncio
import re
from playwright import async_api
from playwright.async_api import expect

async def run_test():
    pw = None
    browser = None
    context = None

    try:
        # Start a Playwright session in asynchronous mode
        pw = await async_api.async_playwright().start()

        # Launch a Chromium browser in headless mode with custom arguments
        browser = await pw.chromium.launch(
            headless=True,
            args=[
                "--window-size=1280,720",
                "--disable-dev-shm-usage",
                "--ipc=host",
                "--single-process"
            ],
        )

        # Create a new browser context (like an incognito window)
        context = await browser.new_context()
        # Wider default timeout to match the agent's DOM-stability budget;
        # auto-waiting Playwright APIs (expect, locator.wait_for) inherit this.
        context.set_default_timeout(15000)

        # Open a new page in the browser context
        page = await context.new_page()

        # Interact with the page elements to simulate user flow
        # -> navigate
        await page.goto("http://localhost:3000")
        try:
            await page.wait_for_load_state("domcontentloaded", timeout=5000)
        except Exception:
            pass
        
        # -> Click the 'Campaigns' link in the left sidebar to open the campaign list.
        # ⚑ Campaigns link
        elem = page.get_by_role('link', name='⚑ Campaigns', exact=True)
        await elem.click(timeout=10000)
        
        # --> Assertions to verify final state
        
        # --> The dashboard shows navigation entries for Campaigns, Review Queue (drafts), Contacts, and Safety Controls.
        await page.locator("xpath=/html/body/div[2]/aside/nav/div[1]/div[2]/a[3]").nth(0).scroll_into_view_if_needed()
        # Assert-outcome: passed
        # Assert: The left navigation shows the 'Campaigns' link.
        await expect(page.locator("xpath=/html/body/div[2]/aside/nav/div[1]/div[2]/a[3]").nth(0)).to_be_visible(timeout=15000), "The left navigation shows the 'Campaigns' link."
        await page.locator("xpath=/html/body/div[2]/aside/nav/div[1]/div[2]/a[2]").nth(0).scroll_into_view_if_needed()
        # Assert-outcome: passed
        # Assert: The left navigation shows the 'Review Queue' (drafts) link.
        await expect(page.locator("xpath=/html/body/div[2]/aside/nav/div[1]/div[2]/a[2]").nth(0)).to_be_visible(timeout=15000), "The left navigation shows the 'Review Queue' (drafts) link."
        
        # --> The Outreach Campaigns page was opened (URL contains /campaigns) and shows the campaign area.
        # Assert-outcome: passed
        # Assert: The browser navigated to the /campaigns page.
        await expect(page).to_have_url(re.compile("/campaigns"), timeout=15000), "The browser navigated to the /campaigns page."
        await asyncio.sleep(5)

    finally:
        if context:
            await context.close()
        if browser:
            await browser.close()
        if pw:
            await pw.stop()

asyncio.run(run_test())
    