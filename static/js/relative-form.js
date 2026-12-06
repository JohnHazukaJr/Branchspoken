// Adding a relative (relative-form.html)
// Only shows what makes sense for the choices made so far:
// "they're [spouse]'s child too" only when adding a child, and the name and dates
// only when adding someone new rather than placing someone already in the family.

const relationChoices = document.querySelectorAll('input[name="as"]');
const alsoSpouse = document.querySelector('#also-spouse-choice');
const existingPicker = document.querySelector('#existing');
const details = document.querySelectorAll('.person-details');
const nameFields = document.querySelectorAll('#first-name, #last-name');

function showSpouseChoice() {
  if (!alsoSpouse) return;
  const chosen = document.querySelector('input[name="as"]:checked');
  alsoSpouse.hidden = !chosen || chosen.value !== 'child';
}

function showDetails() {
  const placingSomeone = existingPicker && existingPicker.value !== '';
  details.forEach((part) => {
    part.hidden = placingSomeone;
  });
  // a new person needs a name, someone already in the family has one
  nameFields.forEach((field) => {
    field.required = !placingSomeone;
  });
}

relationChoices.forEach((choice) => choice.addEventListener('change', showSpouseChoice));
if (existingPicker) existingPicker.addEventListener('change', showDetails);

showSpouseChoice();
showDetails();
