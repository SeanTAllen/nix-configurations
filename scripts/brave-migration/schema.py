import re
from urllib.parse import parse_qsl, urlsplit, urlunsplit

DIRECTORIES = ("Default", "Profile 1", "Profile 2")
EXTENSION_ID = re.compile(r"[a-p]{32}")
BOOLS = [
    "alternate_error_pages.enabled",
    "bookmark_bar.show_on_all_tabs",
    "browser.pin_split_tab_button",
    "browser.theme.follows_system_colors",
    "brave.autocomplete_enabled",
    "brave.enable_media_router_on_restart",
    "brave.enable_window_closing_confirm",
    "brave.fb_embed_default",
    "brave.linkedin_embed_default",
    "brave.twitter_embed_default",
    "brave.top_site_suggestions_enabled",
    "brave.new_tab_page.show_background_image",
    "brave.new_tab_page.show_brave_vpn",
    "brave.new_tab_page.show_rewards",
    "brave.new_tab_page.show_stats",
    "brave.new_tab_page.show_together",
    "brave.new_tab_page.show_clock",
    "brave.new_tab_page.show_top_sites",
    "brave.shields.advanced_view_enabled",
    "brave.show_bookmarks_button",
    "brave.show_side_panel_button",
    "brave.tabs.vertical_tabs_enabled",
    "brave.tabs.vertical_tabs_collapsed",
    "brave.tabs.vertical_tabs_floating_enabled",
    "brave.tabs.vertical_tabs_on_right",
    "brave.tabs.vertical_tabs_show_title_on_window",
    "brave.omnibox.bookmark_suggestions_enabled",
    "brave.omnibox.commander_suggestions_enabled",
    "brave.omnibox.history_suggestions_enabled",
    "brave.wallet.show_wallet_icon_on_toolbar",
    "brave.today.show_on_ntp",
    "brave.today.should_show_toolbar_button",
    "ntp.custom_links_visible",
    "ntp.shortcust_visible",
    "ntp.enterprise_shortcuts_visible",
    "custom_links.initialized",
    "accessibility.captions.headless_caption_enabled",
    "settings.force_google_safesearch",
    "download.prompt_for_download",
    "extensions.ui.developer_mode_disabled",
]
INTS = [
    "profile.avatar_index",
    "bookmark_bar.visibility_state",
    "browser.theme.color_scheme2",
    "brave.tabs.hover_mode",
    "brave.sidebar.sidebar_show_option",
    "profile.default_content_setting_values.autoplay",
    "profile.default_content_setting_values.cookies",
    "profile.default_content_setting_values.notifications",
    "profile.default_content_setting_values.popups",
    "profile.default_content_setting_values.javascript",
    "profile.default_content_setting_values.geolocation",
    "profile.default_content_setting_values.ads",
    "profile.default_content_setting_values.automatic_downloads",
    "webkit.webprefs.default_font_size",
    "webkit.webprefs.default_fixed_font_size",
    "webkit.webprefs.minimum_font_size",
]
MISSING = object()


def lookup(tree, key, default=None):
    for part in key.split("."):
        if not isinstance(tree, dict) or part not in tree:
            return default
        tree = tree[part]
    return tree


def assign(tree, key, value):
    parts = key.split(".")
    for part in parts[:-1]:
        tree = tree.setdefault(part, {})
    tree[parts[-1]] = value


def portable_background(tree):
    background = lookup(tree, "brave.new_tab_page.background")
    if not isinstance(background, dict) or type(background.get("random")) is not bool:
        return None
    kind = background.get("type")
    value = background.get("selected_value")
    if not isinstance(value, str) or len(value) > 256:
        return None
    if kind == "brave" and value == "":
        return {"type": kind, "random": background["random"], "selected_value": value}
    if kind not in ("color", "solid_color"):
        return None
    color = r"#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})"
    percentage = r"-?\d+(?:\.\d+)?%"
    stop = rf"{color}(?: {percentage})?"
    direction = r"-?\d+(?:\.\d+)?deg"
    radial = rf"{percentage} {percentage} at {percentage} {percentage}"
    gradient = rf"(?:linear-gradient\({direction}|radial-gradient\({radial})(?:, {stop}){{2,}}\)"
    if not re.fullmatch(color, value) and not re.fullmatch(gradient, value):
        return None
    return {"type": kind, "random": background["random"], "selected_value": value}


EXTRA_BOOLS = [
    "brave.rewards.show_brave_rewards_button_in_location_bar",
    "brave.brave_vpn.show_button",
    "brave.ai_chat.show_toolbar_button",
    "brave.ai_chat.autocomplete_provider_enabled",
    "brave.ai_chat.context_menu_enabled",
    "brave.ai_chat.storage_enabled",
    "brave.ai_chat.tab_organization_enabled",
    "brave.brave_ads.sponsored.enabled",
    "brave.brave_ads.should_allow_ads_subdivision_targeting",
    "brave.debounce.enabled",
    "brave.web_view_rounded_corners",
    "bookmark_bar.show_tab_groups",
    "browser.clear_data.cache",
    "browser.clear_data.cookies",
    "browser.clear_data.download_history",
    "custom_handlers.enabled",
    "https_only_mode_enabled",
    "https_first_balanced_mode_enabled",
    "media_router.enable_media_router",
    "omnibox.prevent_url_elisions",
    "privacy_sandbox.first_party_sets_enabled",
    "search.suggest_enabled",
    "tab_search.pinned_to_tabstrip",
    "vertical_tabs.collapsed_state",
]
GLOBAL_BOOLS = [
    "background_mode.enabled",
    "hardware_acceleration_mode.enabled",
    "brave.p3a.enabled",
    "brave.shields.fb_embed_default",
    "brave.shields.adblock_only_mode_enabled",
    "brave.enable_search_suggestions_by_default",
    "user_experience_metrics.reporting_enabled",
]
SHIELDS_RULES = ("cosmeticFilteringV2", "fingerprintingV2", "shieldsAds", "trackers")


def extra_choices(tree):
    result = {}
    for path in EXTRA_BOOLS:
        value = lookup(tree, path)
        if type(value) is bool:
            result[path] = value
    value = lookup(tree, "profile.cookie_controls_mode")
    if type(value) is int and value in (0, 1, 2):
        result["profile.cookie_controls_mode"] = value
    for rule in SHIELDS_RULES:
        path = f"profile.content_settings.exceptions.{rule}.*,*.setting"
        if rule == "cosmeticFilteringV2":
            path += ".cosmeticFilteringV2"
        value = lookup(tree, path)
        if type(value) is int and value in (1, 2, 3):
            result[path] = value
    return result


def global_choices(tree):
    result = {}
    for path in GLOBAL_BOOLS:
        value = lookup(tree, path)
        if type(value) is bool:
            result[path] = value
    mode = lookup(tree, "brave.dark_mode")
    if type(mode) is int and mode in (0, 1, 2):
        result["brave.dark_mode"] = mode
    filters = lookup(tree, "brave.ad_block.custom_filters")
    if isinstance(filters, str) and len(filters) <= 16384:
        cosmetic = r"[A-Za-z0-9.-]+##[A-Za-z0-9 .>#_():-]+"
        if all(not line.strip() or re.fullmatch(cosmetic, line) for line in filters.splitlines()):
            result["brave.ad_block.custom_filters"] = filters
    return result


def pinned_items(prefs, extensions):
    eligible = {e["id"] for e in extensions if not e["theme"]}
    pins = lookup(prefs, "extensions.pinned_extensions", [])
    return list(dict.fromkeys(k for k in pins if isinstance(k, str) and k in eligible))


def settings(tree):
    result = {}
    for paths, cls in ((BOOLS, bool), (INTS, int)):
        for path in paths:
            value = lookup(tree, path)
            if type(value) is cls:
                assign(result, path, value)
    for path, value in extra_choices(tree).items():
        assign(result, path, value)
    background = portable_background(tree)
    if background is not None:
        assign(result, "brave.new_tab_page.background", background)
    langs = lookup(tree, "intl.selected_languages")
    if isinstance(langs, str) and re.fullmatch(r"[a-zA-Z0-9, -]{1,250}", langs):
        assign(result, "intl.selected_languages", langs)
    return result


def web_url(value):
    if not isinstance(value, str) or any(ord(c) < 32 for c in value):
        return False
    try:
        u = urlsplit(value)
        safe_keys = {
            "q",
            "query",
            "search",
            "v",
            "list",
            "id",
            "page",
            "tab",
            "sort",
            "view",
            "lang",
            "hl",
            "t",
            "index",
            "section",
            "category",
            "ref",
            "url",
            "start",
            "end",
        }
        for query in (
            u.query,
            u.fragment.partition("?")[2] or (u.fragment if "=" in u.fragment else ""),
        ):
            for name, val in parse_qsl(query, keep_blank_values=True):
                if name == "feed" and re.fullmatch("[a-zA-Z_-]{1,20}", val):
                    continue
                if name == "pli" and val.isdigit() and len(val) <= 2:
                    continue
                if name == "return" and re.fullmatch(r"/(?!/)[a-zA-Z0-9_./-]{1,100}", val):
                    continue
                if name.casefold() not in safe_keys or "://" in val or len(val) > 180:
                    return False
        if "\\" in value or u.path.lower().endswith(("/oauth/callback", "/oauth2/callback")):
            return False
        return (
            u.scheme in {"http", "https"}
            and bool(u.hostname)
            and u.username is None
            and u.password is None
        )
    except ValueError:
        return False


def portable_url(value):
    if web_url(value):
        u = urlsplit(value)
        return urlunsplit((u.scheme, u.netloc, u.path, u.query, "")) if u.fragment else value
    if not isinstance(value, str) or any(ord(c) < 32 for c in value) or "\\" in value:
        return None
    try:
        u = urlsplit(value)
        if not u.hostname or u.username is not None or u.password is not None:
            return None
        fields = parse_qsl(u.query) + parse_qsl(u.fragment.partition("?")[2] or u.fragment)
        secret = re.compile(
            r"token|signature|signed|password|passwd|credential|secret|api.?key|assertion|session|^sig$|^code$|^key$|^x-amz-|^x-goog-",
            re.IGNORECASE,
        )
        if any(secret.search(k) for k, _ in fields):
            return None
        base = urlunsplit((u.scheme, u.netloc, u.path, "", ""))
        return base if web_url(base) else None
    except ValueError:
        return None


BUILTIN_ENGINES = {"Brave", "DuckDuckGo", "Google", "Bing", "Startpage", "Qwant", "Ecosia"}


def profile_directories(names):
    names = list(names)
    if not names or any(
        not isinstance(n, str) or not re.fullmatch(r"Default|Profile [1-9][0-9]*", n) for n in names
    ):
        raise ValueError("Expected an ordinary Brave profile directory")
    if len(set(names)) != len(names):
        raise ValueError("Duplicate profile directory")
    return names
