// Browser history fixes for pages that answer a form (POST).

// A page made by a POST (wrong password, form errors) is a history entry the browser can only
// show again by sending the form again, so "back" to it shows ERR_CACHE_MISS. replaceState turns
// this entry into a normal GET of the same URL: going back loads a fresh form instead.
if (document.body.dataset.formResult !== undefined) {
  history.replaceState(history.state, "", location.href);
}

// "Go back" links: the CSP blocks href="javascript:...", so the click is handled here.
// With no page to go back to (link opened in a new tab) the link's own href is used
document.addEventListener("click", (event) => {
  const link = event.target.closest("a[data-back]");
  if (link && history.length > 1) {
    event.preventDefault();
    history.back();
  }
});
