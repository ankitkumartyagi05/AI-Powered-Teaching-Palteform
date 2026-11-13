const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December"
];

export const MIN_DOB_YEAR = 1962;

export function calculateAge(isoDate) {
  if (!isoDate) return null;
  const match = String(isoDate).match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const now = new Date();
  let age = now.getFullYear() - year;
  const m = now.getMonth() + 1;
  const d = now.getDate();
  if (m < month || (m === month && d < day)) age -= 1;
  return age;
}

export function initDobCalendar({ container, initialValue = "", onChange }) {
  if (!container) return null;

  const yearSel = container.querySelector("[data-dob-year]");
  const monthSel = container.querySelector("[data-dob-month]");
  const daySel = container.querySelector("[data-dob-day]");
  const hiddenInput = container.querySelector("[data-dob-value]");
  const agePill = container.querySelector("[data-dob-age-pill]");
  const dateHelp = container.querySelector("[data-dob-today-label]");

  function populateYears(selectedYear) {
    const today = new Date();
    const maxYear = today.getFullYear();
    const currentVal = selectedYear || yearSel.value;
    yearSel.innerHTML = `<option value="">Year (1962–${maxYear})</option>`;
    for (let y = maxYear; y >= MIN_DOB_YEAR; y -= 1) {
      const opt = document.createElement("option");
      opt.value = String(y);
      opt.textContent = String(y);
      if (String(y) === String(currentVal)) opt.selected = true;
      yearSel.appendChild(opt);
    }
    if (dateHelp) {
      dateHelp.textContent = `Valid: Jan 1, 1962 – ${today.toLocaleDateString()}`;
    }
  }

  function populateMonths(selectedMonth) {
    const today = new Date();
    const y = Number(yearSel.value);
    const maxMonth = y === today.getFullYear() ? today.getMonth() + 1 : 12;
    const prev = selectedMonth || monthSel.value;
    monthSel.innerHTML = `<option value="">Month</option>`;
    for (let m = 1; m <= maxMonth; m += 1) {
      const opt = document.createElement("option");
      opt.value = String(m).padStart(2, "0");
      opt.textContent = MONTHS[m - 1];
      if (opt.value === String(prev).padStart(2, "0")) opt.selected = true;
      monthSel.appendChild(opt);
    }
  }

  function populateDays(selectedDay) {
    const today = new Date();
    const y = Number(yearSel.value) || 2000;
    const m = Number(monthSel.value) || 1;
    let maxDay = new Date(y, m, 0).getDate();
    if (y === today.getFullYear() && m === today.getMonth() + 1) {
      maxDay = Math.min(maxDay, today.getDate());
    }
    const prev = selectedDay || daySel.value;
    daySel.innerHTML = `<option value="">Day</option>`;
    for (let d = 1; d <= maxDay; d += 1) {
      const opt = document.createElement("option");
      opt.value = String(d).padStart(2, "0");
      opt.textContent = String(d);
      if (opt.value === String(prev).padStart(2, "0")) opt.selected = true;
      daySel.appendChild(opt);
    }
  }

  function syncValue(emit = true) {
    const y = yearSel.value;
    const m = monthSel.value;
    const d = daySel.value;
    const iso = y && m && d ? `${y}-${m}-${d}` : "";
    if (hiddenInput) hiddenInput.value = iso;

    const age = calculateAge(iso);
    const isMinor = age !== null && age < 18;
    if (agePill) {
      if (age === null) {
        agePill.textContent = "Age: Not set";
        agePill.classList.remove("minor");
      } else {
        agePill.textContent = isMinor ? `Age: ${age} (Minor — Guardian Required)` : `Age: ${age}`;
        agePill.classList.toggle("minor", isMinor);
      }
    }
    if (emit && typeof onChange === "function") {
      onChange({ dateOfBirth: iso || null, age, isMinor });
    }
  }

  function setValue(iso) {
    const match = String(iso || "").match(/^(\d{4})-(\d{2})-(\d{2})$/);
    populateYears(match ? match[1] : "");
    populateMonths(match ? match[2] : "");
    populateDays(match ? match[3] : "");
    syncValue(true);
  }

  populateYears("");
  populateMonths("");
  populateDays("");
  if (initialValue) setValue(initialValue);
  else syncValue(false);

  yearSel.addEventListener("change", () => {
    populateMonths(monthSel.value);
    populateDays(daySel.value);
    syncValue(true);
  });

  monthSel.addEventListener("change", () => {
    populateDays(daySel.value);
    syncValue(true);
  });

  daySel.addEventListener("change", () => syncValue(true));

  // Refresh upper bound if midnight passes while page stays open
  const refreshTimer = window.setInterval(() => {
    const prevY = yearSel.value;
    populateYears(prevY);
  }, 60000);

  return {
    setValue,
    getValue: () => (hiddenInput ? hiddenInput.value || null : null),
    destroy: () => window.clearInterval(refreshTimer),
  };
}

