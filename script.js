// Replace this with your deployed Google Apps Script Web App URL
const SCRIPT_URL = "https://script.google.com/macros/s/AKfycbyCGjpiedH944iOzuKYxz2vJwg_Aqvvi01UEJPSsgNN_jy4-8uXxzW8yv42oy-dHiyjzg/exec";

const formCard = document.getElementById("form-card");
const thankYouCard = document.getElementById("thank-you-card");
const form = document.getElementById("lead-form");
const submitBtn = document.getElementById("submit-btn");
const resetBtn = document.getElementById("reset-btn");
const errorBanner = document.getElementById("error-banner");

function showError(message) {
  errorBanner.textContent = message;
  errorBanner.hidden = false;
}

function clearError() {
  errorBanner.textContent = "";
  errorBanner.hidden = true;
}

/**
 * Validates Indian WhatsApp numbers: 10 digits, optionally prefixed with +91, 91, or 0.
 */
function isValidWhatsApp(rawNumber) {
  const cleaned = rawNumber.replace(/[\s\-()]/g, "");
  return /^(\+91|91|0)?[6-9]\d{9}$/.test(cleaned);
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearError();

  if (SCRIPT_URL === "YOUR_GOOGLE_APPS_SCRIPT_WEB_APP_URL") {
    showError(
      "Setup incomplete: please set SCRIPT_URL in landing-page/script.js."
    );
    return;
  }

  const payload = {
    name: form.name.value.trim(),
    business: form.business.value.trim(),
    city: form.city.value.trim(),
    whatsapp: form.whatsapp.value.trim(),
    problem: form.problem.value.trim(),
    current_handling: form.current_handling.value.trim(),
  };

  if (
    !payload.name ||
    !payload.business ||
    !payload.city ||
    !payload.whatsapp ||
    !payload.problem
  ) {
    showError("Please fill in all required fields marked with *.");
    return;
  }

  if (!isValidWhatsApp(payload.whatsapp)) {
    showError("Please enter a valid 10-digit Indian WhatsApp number.");
    return;
  }

  submitBtn.disabled = true;
  submitBtn.textContent = "Submitting...";

  try {
    // Use text/plain to avoid CORS preflight with Google Apps Script Web Apps
    const response = await fetch(SCRIPT_URL, {
      method: "POST",
      headers: { "Content-Type": "text/plain;charset=utf-8" },
      body: JSON.stringify(payload),
      redirect: "follow",
    });

    const result = await response.json();
    if (result.status !== "success") {
      throw new Error(result.message || "Submission failed.");
    }

    form.reset();
    formCard.hidden = true;
    thankYouCard.hidden = false;
  } catch (err) {
    showError(
      err.message || "Could not submit the form. Please try again in a moment."
    );
  } finally {
    submitBtn.disabled = false;
    submitBtn.textContent = "Submit Details";
  }
});

resetBtn.addEventListener("click", () => {
  clearError();
  thankYouCard.hidden = true;
  formCard.hidden = false;
});
