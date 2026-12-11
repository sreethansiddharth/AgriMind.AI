// Success messages for every write the site makes, matched on method + path. Used by api() to show a toast
// after any save, delete, upload or sign-in, so every page and panel gets feedback without wiring each one.
// `null` means "quiet": the screen itself already shows the result (chat replies, read receipts, background work).

type Msg = { title: string; description?: string } | null;
type Rule = [method: string, pattern: RegExp, msg: Msg];

const ID = "[^/]+";
const r = (s: string) => new RegExp(`^${s.replace(/:id/g, ID)}$`);
const m = (title: string, description?: string): Msg => ({ title, description });

const RULES: Rule[] = [
  // Quiet: the page shows the outcome itself, or it happens in the background.
  ["POST", r("/auth/refresh"), null],
  ["POST", r("/assistant/chat"), null],
  ["DELETE", r("/assistant/history"), m("Conversation deleted")],
  ["POST", r("/notifications/:id/read"), null],
  ["POST", r("/auth/mfa/setup"), null],
  ["POST", r("/irrigation/fields/:id/recommendation"), null],
  ["POST", r("/disease-cases/:id/messages"), null],
  ["POST", r("/expert-cases/:id/messages"), null],
  ["POST", r("/auth/reauth"), null],
  ["POST", r("/auth/mfa/step-up"), null],
  ["POST", r("/notifications/push/subscribe"), null],
  ["POST", r("/notifications/push/test"), null],
  ["POST", r("/notifications/push/unsubscribe"), null],
  ["DELETE", r("/notifications/push/subscriptions/:id"), null],

  // Sign-in and account
  ["POST", r("/auth/login"), m("Signed in", "Welcome back to AgriMind.")],
  ["POST", r("/auth/register"), m("Account created", "Check your email to verify your account.")],
  ["POST", r("/auth/logout"), m("Signed out", "See you soon.")],
  ["POST", r("/auth/logout-all"), m("Signed out everywhere", "All other devices have been signed out.")],
  ["POST", r("/auth/send-otp"), m("Code sent", "Enter the code we sent to your phone.")],
  ["POST", r("/auth/verify-otp"), m("Phone verified")],
  ["POST", r("/auth/verify-email"), m("Email verified", "Your account is ready to use.")],
  ["POST", r("/auth/resend-verification"), m("Verification email sent", "Check your inbox (and spam folder).")],
  ["POST", r("/auth/forgot-password"), m("Reset link sent", "If the account exists, an email is on its way.")],
  ["POST", r("/auth/reset-password"), m("Password reset", "You can now sign in with your new password.")],
  ["POST", r("/auth/change-password"), m("Password changed")],
  ["POST", r("/auth/change-email"), m("Email change requested", "Confirm it from the link we sent.")],
  ["POST", r("/auth/mfa/verify"), m("Verified")],
  ["POST", r("/auth/mfa/enable"), m("Two-step sign-in turned on", "Your account is better protected now.")],
  ["POST", r("/auth/mfa/disable"), m("Two-step sign-in turned off")],
  ["DELETE", r("/auth/sessions/:id"), m("Device signed out")],
  ["PATCH", r("/account/profile"), m("Profile updated")],
  ["PUT", r("/account/notification-prefs"), m("Notification settings saved")],
  ["POST", r("/account/consents"), m("Privacy choices saved")],
  ["POST", r("/account/export"), m("Data export requested", "We will let you know when it is ready.")],
  ["POST", r("/account/delete"), m("Account deletion requested")],

  // Farms, fields, crops, tasks
  ["POST", r("/farms"), m("Farm added", "Weather and advice for it will appear shortly.")],
  ["PATCH", r("/farms/:id"), m("Farm updated")],
  ["DELETE", r("/farms/:id"), m("Farm deleted")],
  ["POST", r("/farms/:id/fields"), m("Field added")],
  ["POST", r("/farms/:id/crop-cycles"), m("Crop added", "We will track its growth stages for you.")],
  ["PATCH", r("/farms/:id/crop-cycles/:id"), m("Crop updated")],
  ["POST", r("/farms/:id/tasks"), m("Task added")],
  ["PATCH", r("/tasks/:id"), m("Task updated")],
  ["DELETE", r("/tasks/:id"), m("Task removed")],
  ["POST", r("/farms/:id/finance"), m("Entry saved", "Your farm accounts are up to date.")],
  ["POST", r("/farms/:id/members"), m("Member invited")],
  ["DELETE", r("/farms/:id/members/:id"), m("Member removed")],
  ["POST", r("/farms/:id/organisation"), m("Farm sharing updated")],
  ["POST", r("/irrigation/fields/:id/records"), m("Irrigation recorded")],
  ["POST", r("/weather/alerts/:id/acknowledge"), m("Alert acknowledged")],

  // Soil and plant doctor
  ["POST", r("/soil-tests"), m("Soil test saved", "Crop advice will now use these results.")],
  ["DELETE", r("/soil-tests/:id"), m("Soil test deleted")],
  ["POST", r("/disease-cases"), m("Plant case created", "Add photos so we can check the plant.")],
  ["PATCH", r("/disease-cases/:id"), m("Case updated")],
  ["DELETE", r("/disease-cases/:id"), m("Case deleted")],
  ["POST", r("/disease-cases/:id/attachments"), m("Photo uploaded")],
  ["DELETE", r("/case-attachments/:id"), m("Photo removed")],
  ["POST", r("/crop-scans"), m("Photo check started", "Results will appear in a moment.")],
  ["POST", r("/disease-cases/:id/request-review"), m("Sent for expert review", "An expert will look at your case soon.")],
  ["POST", r("/disease-cases/:id/feedback"), m("Thanks for your feedback")],

  // Experts
  ["POST", r("/experts/apply"), m("Application sent", "We will review it and get back to you.")],
  ["POST", r("/experts/me/availability"), m("Availability updated")],
  ["POST", r("/expert-cases/:id/assign"), m("Case assigned")],
  ["POST", r("/expert-cases/:id/respond"), m("Response sent")],
  ["POST", r("/expert-cases/:id/assessment"), m("Assessment saved")],

  // Organisations, support, notifications
  ["POST", r("/organisations"), m("Organisation created")],
  ["POST", r("/organisations/:id/invitation"), m("Invitation updated")],
  ["POST", r("/organisations/:id/members"), m("Member invited")],
  ["PATCH", r("/organisations/:id/members/:id"), m("Member updated")],
  ["DELETE", r("/organisations/:id/members/:id"), m("Member removed")],
  ["POST", r("/support/tickets"), m("Request sent", "Our support team will reply soon.")],
  ["POST", r("/notifications/read-all"), m("All notifications marked as read")],

  // Admin
  ["POST", r("/admin/.*"), m("Done", "The change has been saved.")],
  ["PATCH", r("/admin/.*"), m("Saved")],
];

/** The success toast for a request, `null` for quiet requests. */
export function successMessage(method: string, path: string): Msg {
  const clean = path.split("?")[0];
  for (const [meth, re, msg] of RULES) if (meth === method && re.test(clean)) return msg;
  // Anything not listed still gets feedback.
  return method === "DELETE" ? m("Deleted") : m("Saved");
}

/** Requests whose failures the page already explains, or that fail as part of normal flow. */
export function isQuietError(method: string, path: string): boolean {
  const clean = path.split("?")[0];
  // The phone notifications panel shows its own failure messages.
  if (method !== "GET" && clean.startsWith("/notifications/push/")) return true;
  return clean === "/auth/refresh" || clean === "/auth/me" || (method === "GET" && clean.startsWith("/auth/"));
}
