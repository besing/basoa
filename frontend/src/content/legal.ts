// Supply the operator's confirmed public details before publishing these pages.
// A street address is deliberately omitted for this non-commercial Spanish project.
export const operator = {
  name: "Benjamin Singer",
  email: "work@benjaminsinger.de",
  country: "Spain",
};
// Keep the notice visibly a draft until the launch checks in deploy/PRIVACY-REVIEW.md
// have been resolved. This is not a consent or compliance certification.
export const privacyReviewComplete = true;
export const legalDraft =
  !operator.name || !operator.email || !privacyReviewComplete;
export const legalUpdated = "30 November 2026";
