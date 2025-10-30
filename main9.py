# -----------------------------------------------------------------------------
# 🧩 Facebook Story Viewing Automation Script
# -----------------------------------------------------------------------------

import os
import sys
import json
import time
import random
import logging
import subprocess
from pathlib import Path
from datetime import datetime

# Third-party libraries
try:
    from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightError
    import psutil
except ImportError:
    print("Required libraries not found. Please install them using:")
    print("pip install -r requirements.txt")
    sys.exit(1)


# --- CONFIGURATION & SETUP ---

CONFIG_FILE = "config.json"

def setup_logging(config):
    """Configures logging to file and console."""
    if not config.get("enable_logging", True):
        logging.disable(logging.CRITICAL)
        return

    log_formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)

    # File handler with daily rotation
    log_filename = f"activity_log_{datetime.now().strftime('%Y-%m-%d')}.txt"
    file_handler = logging.FileHandler(log_filename, mode='a')
    file_handler.setFormatter(log_formatter)
    root_logger.addHandler(file_handler)

    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(log_formatter)
    root_logger.addHandler(console_handler)

    logging.info("Logging initialized.")

def load_config():
    """Loads configuration from config.json."""
    if not Path(CONFIG_FILE).exists():
        logging.error(f"{CONFIG_FILE} not found. A default file has been created.")
        logging.error("Please fill in your details in config.json and restart the script.")
        # Create a default config file
        default_config = {
          "chrome_path": "",
          "profiles_path": "",
          "target_url": "https://www.facebook.com/examplepage",
          "gap_between_profiles_min": 2,
          "gap_random_range_sec": 30,
          "view_time_per_story_sec": 7,
          "view_time_random_sec": 2,
          "max_time_per_profile_min": 6,
          "cycle_cooldown_min": 10,
          "cycle_random_jitter_min": 3,
          "num_cycles": 0,
          "randomize_profile_order": False,
          "enable_logging": True
        }
        with open(CONFIG_FILE, 'w') as f:
            json.dump(default_config, f, indent=2)
        sys.exit(1)

    with open(CONFIG_FILE, 'r') as f:
        config = json.load(f)
    logging.info("Configuration loaded successfully.")
    return config

def find_chrome_executable():
    """Auto-detects the path to the Chrome executable."""
    if sys.platform == "win32":
        possible_paths = [
            Path(os.environ["ProgramFiles"]) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(os.environ["ProgramFiles(x86)"]) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(os.environ["LOCALAPPDATA"]) / "Google" / "Chrome" / "Application" / "chrome.exe",
        ]
    elif sys.platform == "darwin": # macOS
        possible_paths = [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")]
    else: # Linux
        possible_paths = [Path("/usr/bin/google-chrome"), Path("/opt/google/chrome/chrome")]

    for path in possible_paths:
        if path.exists():
            logging.info(f"Auto-detected Chrome executable at: {path}")
            return str(path)
    return None

def find_chrome_profiles(user_data_path_str):
    """Finds all valid Chrome profiles in the User Data directory."""
    user_data_path = Path(user_data_path_str)
    if not user_data_path.is_dir():
        logging.error(f"Chrome User Data path does not exist: {user_data_path}")
        return []

    profiles = []
    for item in user_data_path.iterdir():
        if item.is_dir() and (item.name == "Default" or item.name.startswith("Profile")):
            if (item / "Preferences").exists():
                profiles.append(item.name)

    logging.info(f"Found {len(profiles)} valid profiles: {profiles}")
    return profiles

def get_default_user_data_path():
    """Gets the default Chrome User Data path for the current OS."""
    if sys.platform == "win32":
        return Path(os.environ["LOCALAPPDATA"]) / "Google" / "Chrome" / "User Data"
    elif sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Google" / "Chrome"
    else: # Linux
        return Path.home() / ".config" / "google-chrome"
    return None


# --- AUTOMATION CORE ---

def random_delay(base_seconds, random_range=0):
    """Creates a human-like delay."""
    time.sleep(base_seconds + random.uniform(0, random_range))

def process_profile(profile_name, config, chrome_path):
    """
    Main function to process a single Chrome profile.
    Launches Chrome, navigates to the URL, and views stories.
    This version launches the browser as a separate process and connects to it.
    """
    status = "SUCCESS"
    stories_viewed = 0
    error_message = "None"
    start_time = datetime.now()
    browser_process = None

    logging.info(f"--- Starting processing for Profile: {profile_name} ---")

    try:
        port = 9222  # Debugging port
        command = [
            chrome_path,
            f'--user-data-dir={config["profiles_path"]}',
            f'--profile-directory={profile_name}',
            f'--remote-debugging-port={port}',
            '--no-first-run',
            '--no-default-browser-check',
            '--disable-gpu',
            # Add the target URL here so the browser opens it directly
            config['target_url']
        ]
        
        logging.info("Launching browser as a separate process...")
        browser_process = subprocess.Popen(command)
        
        # Wait for the browser to launch and open the page
        logging.info("Waiting 15 seconds for browser to initialize and load page...")
        time.sleep(15)

        with sync_playwright() as p:
            # Connect to the already running browser instance
            logging.info(f"Connecting Playwright to browser on port {port}...")
            browser = p.chromium.connect_over_cdp(f"http://localhost:{port}")
            context = browser.contexts[0]
            
            # Find the page that was opened by the browser at launch
            page = None
            for p_instance in context.pages:
                if config['target_url'] in p_instance.url:
                    page = p_instance
                    break
            
            if not page:
                logging.warning("Target page not found, using the first available page.")
                page = context.pages[0] if context.pages else context.new_page()
                logging.info(f"Navigating to {config['target_url']}...")
                page.goto(config['target_url'], timeout=60000, wait_until='domcontentloaded')

            logging.info("Successfully connected. Waiting for dynamic content...")
            random_delay(5, 5)
            
            # Perform a small scroll to mimic human behavior
            logging.info("Performing a small scroll to mimic human behavior...")
            page.mouse.wheel(0, random.randint(400, 700))
            random_delay(2, 2)
            
            story_thumb = None
            logging.info("Searching for story using click-and-reveal method (v1.9)...")
            
            try:
                # 1. Refined selector for the main profile picture area to click.
                click_target_selector = '//div[@data-pagelet="ProfileTimeline"]//div[@aria-label][@role="button"]'
                
                logging.info(f"Attempting to click profile picture area: {click_target_selector}")
                page.wait_for_selector(click_target_selector, state='visible', timeout=30000)
                click_target = page.query_selector(click_target_selector)

                if click_target:
                    logging.info("Profile picture area found. Clicking to reveal options...")
                    click_target.click(timeout=5000)
                    random_delay(2, 1)

                    # 2. Refined selector for the "View story" button inside the revealed menu.
                    story_button_selector = '//div[(@role="dialog" or @role="menu" or @role="tooltip")]//*[text()="View story"]/ancestor-or-self::*[@role="menuitem" or @role="link"][1]'
                    
                    logging.info(f"Searching for 'View story' button in menu: {story_button_selector}")
                    page.wait_for_selector(story_button_selector, state='visible', timeout=10000)
                    story_thumb = page.query_selector(story_button_selector)

                    if story_thumb:
                        logging.info("Success! 'View story' button found after click.")
                    else:
                        logging.warning("Clicked profile picture, but 'View story' button did not appear.")
                else:
                    logging.warning("Could not find the main profile picture area to click.")

            except PlaywrightError as e:
                logging.error(f"Error during click-and-reveal process: {e}")
                story_thumb = None
            
            if not story_thumb:
                screenshot_dir = Path("debug_screenshots")
                screenshot_dir.mkdir(exist_ok=True)
                screenshot_path = screenshot_dir / f"no_stories_found_{profile_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                page.screenshot(path=str(screenshot_path))
                
                logging.warning("No visible stories found using the click-and-reveal method.")
                logging.warning(f"A screenshot has been saved for debugging: {screenshot_path}")
                status = "NO_STORIES"
                error_message = "Story thumbnail not found after click."
            else:
                logging.info("Story thumbnail found. Clicking to open.")
                story_thumb.click()
                random_delay(3, 2)

                profile_start_time = time.time()
                max_time = config['max_time_per_profile_min'] * 60
                
                while (time.time() - profile_start_time) < max_time:
                    stories_viewed += 1
                    logging.info(f"Viewing story #{stories_viewed}...")
                    
                    view_time = config['view_time_per_story_sec']
                    view_jitter = config['view_time_random_sec']
                    random_delay(view_time, view_jitter)

                    next_button_selector = 'button[aria-label="Next story"], div[aria-label="Next story"]'
                    next_button = page.query_selector(next_button_selector)
                    
                    if next_button and next_button.is_visible():
                        logging.info("Clicking 'Next story' button.")
                        next_button.click()
                    else:
                        logging.info("No 'Next story' button found. Assuming end of stories.")
                        break
            
                page.keyboard.press("Escape")
                logging.info("Closed story viewer.")
                random_delay(2, 2)

            browser.close()

    except Exception as e:
        logging.error(f"An unexpected error occurred with profile {profile_name}: {e}")
        status = "ERROR"
        error_message = str(e)
    
    finally:
        if browser_process:
            logging.info("Terminating browser process...")
            try:
                parent = psutil.Process(browser_process.pid)
                for child in parent.children(recursive=True):
                    child.kill()
                parent.kill()
                logging.info("Browser process and children terminated successfully.")
            except psutil.NoSuchProcess:
                logging.warning("Browser process already terminated.")
            except Exception as e:
                logging.error(f"Error killing process tree: {e}")

    end_time = datetime.now()
    duration = (end_time - start_time).total_seconds()
    logging.info(f"--- Finished processing Profile: {profile_name} in {duration:.2f}s. Stories viewed: {stories_viewed}. Status: {status} ---")

    return {
        "profile_name": profile_name,
        "start_time": start_time.strftime('%Y-%m-%d %H:%M:%S'),
        "end_time": end_time.strftime('%Y-%m-%d %H:%M:%S'),
        "stories_viewed": stories_viewed,
        "status": status,
        "error": error_message
    }

# --- MAIN EXECUTION ---

def main():
    """Main function to orchestrate the automation process."""
    config = load_config()
    setup_logging(config)

    # --- Initial User Setup ---
    chrome_path = config.get("chrome_path")
    if not chrome_path or not Path(chrome_path).exists():
        logging.warning("Chrome path not specified or invalid in config. Auto-detecting...")
        chrome_path = find_chrome_executable()
        if not chrome_path:
            logging.error("Could not find Chrome. Please specify the path in config.json")
            sys.exit(1)
        config['chrome_path'] = chrome_path

    profiles_path = config.get("profiles_path")
    if not profiles_path or not Path(profiles_path).is_dir():
        logging.warning("Profiles path not specified in config. Using default path.")
        profiles_path = str(get_default_user_data_path())
        config['profiles_path'] = profiles_path

    profiles = find_chrome_profiles(profiles_path)
    if not profiles:
        logging.error("No Chrome profiles were found. Exiting.")
        sys.exit(1)
    
    if len(profiles) != 20:
        print(f"\nWARNING: Found {len(profiles)} profiles, but the target is 20.")
        if input("Continue anyway? (y/n): ").lower() != 'y':
            sys.exit(0)

    if "examplepage" in config['target_url']:
        try:
            config['target_url'] = input(f"Please enter the target Facebook Page URL: ")
        except EOFError:
            logging.error("Could not read URL from input. Please set it in config.json.")
            sys.exit(1)


    print("\n--- Automation Starting ---")
    print(f"Target URL: {config['target_url']}")
    print(f"Profiles to process ({len(profiles)}): {', '.join(profiles)}")
    print("Press Ctrl-C to stop gracefully.")
    print("---------------------------\n")
    time.sleep(5)

    # --- Main Loop ---
    cycle_num = 1
    stop_flag = Path("stop.flag")

    try:
        while True:
            if stop_flag.exists():
                logging.info("stop.flag file detected. Shutting down gracefully.")
                os.remove(stop_flag)
                break
            
            logging.info(f"========= STARTING CYCLE #{cycle_num} =========")
            cycle_start_time = time.time()
            total_stories_in_cycle = 0

            profile_order = profiles[:]
            if config.get("randomize_profile_order", False):
                random.shuffle(profile_order)
                logging.info(f"Profile order randomized for this cycle.")
            
            for i, profile_name in enumerate(profile_order):
                if stop_flag.exists():
                    logging.info("Stop flag detected during cycle. Stopping...")
                    break
                
                logging.info(f"Cycle {cycle_num} - Processing profile {i+1}/{len(profile_order)}: {profile_name}")
                
                result = process_profile(profile_name, config, chrome_path)
                total_stories_in_cycle += result["stories_viewed"]
                
                # Log cycle progress to main log file
                log_message = (
                    f"CycleNo: {cycle_num} | Profile: {result['profile_name']} | "
                    f"StartTime: {result['start_time']} | EndTime: {result['end_time']} | "
                    f"StoriesViewed: {result['stories_viewed']} | Status: {result['status']} | "
                    f"Error: {result['error']}"
                )
                logging.info(log_message)

                if i < len(profile_order) - 1: # Don't wait after the last profile
                    gap_min = config['gap_between_profiles_min'] * 60
                    gap_jitter = config['gap_random_range_sec']
                    wait_time = max(0, gap_min + random.uniform(-gap_jitter, gap_jitter))
                    logging.info(f"Waiting for {wait_time:.2f} seconds before next profile...")
                    time.sleep(wait_time)

            if stop_flag.exists(): break

            cycle_duration = time.time() - cycle_start_time
            logging.info(f"========= COMPLETED CYCLE #{cycle_num} in {cycle_duration/60:.2f} minutes =========")
            logging.info(f"Total stories viewed in this cycle: {total_stories_in_cycle}")

            if config['num_cycles'] != 0 and cycle_num >= config['num_cycles']:
                logging.info(f"Completed specified number of cycles ({config['num_cycles']}). Exiting.")
                break

            cycle_num += 1
            
            # Cooldown period before next cycle
            cooldown_min = config['cycle_cooldown_min'] * 60
            cooldown_jitter = config['cycle_random_jitter_min'] * 60
            cooldown_time = max(0, cooldown_min + random.uniform(-cooldown_jitter, cooldown_jitter))
            logging.info(f"Cycle cooldown. Waiting for {cooldown_time/60:.2f} minutes before starting the next cycle...")
            time.sleep(cooldown_time)

    except KeyboardInterrupt:
        logging.info("\nCtrl-C detected. Shutting down gracefully...")
    finally:
        if stop_flag.exists():
            os.remove(stop_flag)
        logging.info("Automation has stopped.")


if __name__ == "__main__":
    main()

