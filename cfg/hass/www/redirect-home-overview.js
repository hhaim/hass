function redirectHomeOverview() {
  const { pathname, search, hash } = window.location;
  if (pathname === "/home/overview" || pathname === "/home/overview/") {
    window.location.replace(`/lovelace${search}${hash}`);
  }
}

window.addEventListener("location-changed", redirectHomeOverview);
window.addEventListener("popstate", redirectHomeOverview);
redirectHomeOverview();
