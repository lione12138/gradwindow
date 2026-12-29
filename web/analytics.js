(() => {
  if (location.origin !== "https://gradwindow.com") return;

  // Only public navigation and campaign links. Skip account, subscription,
  // free-text search and unknown parameters before loading any third-party code.
  const publicKey =
    /^(university|ranking|region|country|intake|status|group|sort|rank|applicant|deadline|dates|utm_[a-z_]+|gclid|fbclid)$/i;
  for (const [key, value] of new URLSearchParams(location.search)) {
    if (!publicKey.test(key) || value.includes("@")) return;
  }
  if (
    location.hash &&
    !/^#(application-board|methodology|next-deadline|browse-subjects|(?:window|round|area)-[\w-]+)$/.test(
      location.hash,
    )
  )
    return;

  const beacon = document.createElement("script");
  beacon.async = true;
  beacon.fetchPriority = "low";
  beacon.referrerPolicy = "no-referrer";
  beacon.dataset.cfBeacon = JSON.stringify({
    token: "02939949076c423f953d11db0caade78",
    spa: false,
  });
  beacon.src = "https://static.cloudflareinsights.com/beacon.min.js";
  document.head.append(beacon);
})();
