// Family tree (tree.html)
// Switches to another family tree as soon as one is picked with a mouse or finger.
// Arrowing through the list with a keyboard doesn't jump away: the Show button does it.

const familyPicker = document.querySelector('#family');

if (familyPicker) {
  const showButton = familyPicker.form.querySelector('button');
  let usingKeys = false;

  // keep the picker in sync with the family in the address bar
  const params = new URLSearchParams(window.location.search);
  if (params.has('family')) {
    familyPicker.value = params.get('family');
  }

  showButton.hidden = true;
  familyPicker.addEventListener('keydown', () => { usingKeys = true; });
  familyPicker.addEventListener('pointerdown', () => { usingKeys = false; });
  familyPicker.addEventListener('change', () => {
    if (usingKeys) {
      showButton.hidden = false;
    } else {
      familyPicker.form.submit();
    }
  });
}

// On a phone a big family is wider than the screen: start with you in the middle.
const treeScroll = document.querySelector('.tree-scroll');
const you = treeScroll && treeScroll.querySelector('.you');

if (you && treeScroll.scrollWidth > treeScroll.clientWidth) {
  const middle = you.getBoundingClientRect().left + you.offsetWidth / 2 - treeScroll.getBoundingClientRect().left;
  treeScroll.scrollLeft += middle - treeScroll.clientWidth / 2;
}
