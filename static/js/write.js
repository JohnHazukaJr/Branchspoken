// Writing or editing a story (write.html), and adding to the shoebox (scan.html)
// Checks the photo and "who is this about" before anything is uploaded,
// shows the photo before saving, links selected words to a shoebox record,
// stops a story being saved twice, and warns before leaving with words that haven't been saved.
// The form still works without this, the server checks everything again.

const form = document.querySelector('.page-write form');
const photoInput = document.querySelector('#photo');
const aboutBoxes = Array.from(document.querySelectorAll('input[name="about"]'));
const saveButton = form.querySelector('button[type="submit"]');
const saveLabel = saveButton.textContent;

// same limit as MAX_CONTENT_LENGTH in app.py
const MAX_BYTES = 25 * 1024 * 1024;
const IMAGE_TYPES = ['image/jpeg', 'image/png', 'image/gif', 'image/webp'];

let changed = false;
let saving = false;


// ---------- Photo ----------

let preview = null;

function showPreview(file) {
  if (!preview) {
    preview = document.createElement('img');
    preview.className = 'photo-preview';
    preview.alt = 'The photo you picked';
    photoInput.parentElement.append(preview);
  }
  URL.revokeObjectURL(preview.src);
  preview.src = URL.createObjectURL(file);
  preview.hidden = false;
}

function checkPhoto() {
  const file = photoInput.files[0];
  let problem = '';

  if (file && !IMAGE_TYPES.includes(file.type)) {
    problem = 'Pick a photo: a JPG, PNG, GIF or WebP.';
  } else if (file && file.size > MAX_BYTES) {
    const megabytes = Math.round(file.size / (1024 * 1024));
    problem = `That photo is ${megabytes} MB. Photos can be up to 25 MB.`;
  }

  photoInput.setCustomValidity(problem);
  if (problem) {
    photoInput.reportValidity();
  }

  if (file && !problem) {
    showPreview(file);
  } else if (preview) {
    preview.hidden = true;
  }
}

photoInput.addEventListener('change', checkPhoto);


// ---------- A new recording, when editing ----------

const audioInput = document.querySelector('#audio');
const durationInput = document.querySelector('#duration');

// the server works out "4 min" from how long the recording runs
if (audioInput && durationInput) {
  audioInput.addEventListener('change', () => {
    durationInput.value = '';
    const file = audioInput.files[0];
    if (!file) return;
    const probe = new Audio(URL.createObjectURL(file));
    probe.addEventListener('loadedmetadata', () => {
      if (Number.isFinite(probe.duration)) durationInput.value = Math.round(probe.duration);
      URL.revokeObjectURL(probe.src);
    });
  });
}


// ---------- Linking words to the shoebox ----------

const linker = document.querySelector('.record-linker');
const storyBox = document.querySelector('#story');

if (linker && storyBox) {
  linker.hidden = false;
  const recordPicker = linker.querySelector('#link-record');

  linker.querySelector('#link-words').addEventListener('click', () => {
    const start = storyBox.selectionStart;
    const end = storyBox.selectionEnd;
    // no words picked: use the record's own title
    const words = storyBox.value.slice(start, end).trim()
      || recordPicker.selectedOptions[0].textContent.split(',')[0].trim();
    const linked = `[${words.replace(/[[\]]/g, '')}](${recordPicker.value})`;
    storyBox.setRangeText(linked, start, end, 'end');
    storyBox.focus();
    changed = true;
  });
}


// ---------- Who the story is about ----------

// the browser can't require "at least one" checkbox, so the first one carries the message
function checkAbout() {
  if (aboutBoxes.length === 0) return;
  const picked = aboutBoxes.some((box) => box.checked);
  aboutBoxes[0].setCustomValidity(picked ? '' : 'Pick at least one person the story is about.');
}

aboutBoxes.forEach((box) => box.addEventListener('change', checkAbout));
checkAbout();


// ---------- Saving ----------

form.addEventListener('input', () => {
  changed = true;
});

// only runs once the browser's own checks have passed
form.addEventListener('submit', () => {
  saving = true;
  saveButton.disabled = true;
  saveButton.textContent = 'Saving…';
});

window.addEventListener('beforeunload', (event) => {
  if (changed && !saving) {
    event.preventDefault();
    event.returnValue = '';
  }
});

// coming back with the Back button: the form can be used again
window.addEventListener('pageshow', () => {
  saving = false;
  saveButton.disabled = false;
  saveButton.textContent = saveLabel;
});
