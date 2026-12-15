/**
 * Google Apps Script Web App to save and serve lead form submissions.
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
 * Health check or JSON leads feed (?action=leads).
 * Returns leads sorted newest-first.
 */
function doGet(e) {
  if (e && e.parameter && e.parameter.action === "leads") {
    try {
      if (
        typeof DASHBOARD_PIN === "undefined" ||
        String(e.parameter.pin || "") !== DASHBOARD_PIN
      ) {
        return jsonResponse({
          status: "error",
          message: "Invalid PIN.",
        });
      }

      const sheet = getOrCreateLeadsSheet();
      const lastRow = sheet.getLastRow();
      const leads = [];

      if (lastRow > 1) {
        const values = sheet
          .getRange(2, 1, lastRow - 1, HEADERS.length)
          .getValues();

        for (let i = 0; i < values.length; i++) {
          const row = values[i];
          leads.push({
            timestamp: row[0] instanceof Date ? row[0].toISOString() : String(row[0]),
            name: String(row[1] || ""),
            business: String(row[2] || ""),
            city: String(row[3] || ""),
            whatsapp: String(row[4] || ""),
            problem: String(row[5] || ""),
            current_handling: String(row[6] || ""),
          });
        }

        // Ensure newest-first order regardless of how older rows were inserted
        leads.sort((a, b) => new Date(b.timestamp) - new Date(a.timestamp));
      }

      return jsonResponse({
        status: "success",
        total: leads.length,
        leads: leads,
      });
    } catch (err) {
      return jsonResponse({
        status: "error",
        message: err.message || "Failed to read leads.",
      });
    }
  }

  return jsonResponse({
    status: "ok",
    message: "Lead collection webhook is live.",
  });
}

/**
 * Handles form submissions via POST.
 * Inserts the new lead at row 2 so the latest lead is always at the top.
 */
function doPost(e) {
  try {
    const data = parseRequestData(e);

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

    // Insert right below header (row 2) so latest entries appear on top
    sheet.insertRowBefore(2);
    sheet.getRange(2, 1, 1, row.length).setValues([row]);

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
