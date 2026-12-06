// The account menu at the top of every page: close it on Escape or a click elsewhere.
document.addEventListener("DOMContentLoaded", () => {
  const menu = document.querySelector(".account-menu");
  if (!menu) return;

  document.addEventListener("click", (event) => {
    if (menu.open && !menu.contains(event.target)) menu.open = false;
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && menu.open) {
      menu.open = false;
      menu.querySelector("summary").focus();
    }
  });
});
