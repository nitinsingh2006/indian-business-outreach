/**
 * Google Apps Script Web App to save lead form submissions to Google Sheets.
 *
 * Setup:
 * 1. Create a new Google Sheet.
 * 2. Go to Extensions > Apps Script.
 * 3. Paste this code into Code.gs and save.
 * 4. Click Deploy > New deployment > Select type: Web app.
 * 5. Set "Execute as": Me, "Who has access": Anyone.
 * 6. Deploy and copy the Web App URL into landing-page/script.js.
 */

const SHEET_NAME = "Leads";

const HEADERS = [
  "Timestamp",
  "Name",
  "Business Name & Type",
  "City",
  "WhatsApp Number",
  "Biggest Problem",
  "Current Handling",
];

/**
 * Health check endpoint for GET requests.
 */
function doGet() {
  return jsonResponse({
    status: "ok",
    message: "Lead collection webhook is live.",
  });
}

/**
 * Handles form submissions via POST.
 * Expects JSON body sent as text/plain (avoids CORS preflight) or form parameters.
 */
function doPost(e) {
  try {
    const data = parseRequestData(e);

    // Basic server-side validation for required fields
    const requiredFields = ["name", "business", "city", "whatsapp", "problem"];
    for (const field of requiredFields) {
      if (!data[field] || String(data[field]).trim() === "") {
        return jsonResponse({
          status: "error",
          message: "Missing required field: " + field,
        });
      }
    }

    const sheet = getOrCreateLeadsSheet();

    const row = [
      new Date(),
      String(data.name).trim(),
      String(data.business).trim(),
      String(data.city).trim(),
      String(data.whatsapp).trim(),
      String(data.problem).trim(),
      data.current_handling ? String(data.current_handling).trim() : "",
    ];

    sheet.appendRow(row);

    return jsonResponse({
      status: "success",
      message: "Lead saved successfully.",
    });
  } catch (err) {
    return jsonResponse({
      status: "error",
      message: err.message || "Unexpected server error.",
    });
  }
}

/**
 * Parses JSON payload from e.postData.contents or falls back to e.parameter.
 */
function parseRequestData(e) {
  if (e && e.postData && e.postData.contents) {
    try {
      return JSON.parse(e.postData.contents);
    } catch (_) {
      // Fall back to form-encoded parameters if not JSON
    }
  }
  return (e && e.parameter) || {};
}

/**
 * Returns the Leads sheet, creating it with headers if it does not exist.
 */
function getOrCreateLeadsSheet() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sheet = ss.getSheetByName(SHEET_NAME);

  if (!sheet) {
    sheet = ss.insertSheet(SHEET_NAME);
  }

  if (sheet.getLastRow() === 0) {
    sheet.appendRow(HEADERS);
    sheet.getRange(1, 1, 1, HEADERS.length).setFontWeight("bold");
    sheet.setFrozenRows(1);
  }

  return sheet;
}

/**
 * Helper to return a JSON response.
 */
function jsonResponse(payload) {
  return ContentService.createTextOutput(JSON.stringify(payload)).setMimeType(
    ContentService.MimeType.JSON
  );
}
