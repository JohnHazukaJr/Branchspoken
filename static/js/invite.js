// Family page (family.html)
// "Copy link" and "Copy message" copy the field named in their data-copy,
// and a Keeper's role picker saves as soon as a new role is picked with a mouse
// or finger. With a keyboard, arrowing through the roles doesn't save: Save does.

document.querySelectorAll('[data-copy]').forEach((button) => {
  const field = document.getElementById(button.dataset.copy);
  const label = button.textContent;

  button.addEventListener('click', async () => {
    const text = field.value;

    try {
      await navigator.clipboard.writeText(text);
    } catch (error) {
      // older browsers: select the text so it can be copied by hand
      field.select();
      button.textContent = 'Press Ctrl+C to copy';
      return;
    }

    button.textContent = 'Copied!';
    setTimeout(() => {
      button.textContent = label;
    }, 2000);
  });
});

document.querySelectorAll('.change-role').forEach((form) => {
  const select = form.querySelector('select');
  const save = form.querySelector('button');
  let usingKeys = false;

  save.hidden = true;
  select.addEventListener('keydown', () => { usingKeys = true; });
  select.addEventListener('pointerdown', () => { usingKeys = false; });
  select.addEventListener('change', () => {
    if (usingKeys) {
      save.hidden = false;
    } else {
      form.submit();
    }
  });
});
