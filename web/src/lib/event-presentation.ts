const categories: Record<string, [string, string, string]> = {
  SCHOOL_VISIT: ["School Visit", "school-visit", "bg-[#FEF3C7] text-[#92400E]"],
  MOCK_INTERVIEW: ["Mock Interview", "mock-interview", "bg-[#E0F2FE] text-[#0369A1]"],
  BGV: ["BGV Support", "bgv-support", "bg-[#EDE9FE] text-[#6D28D9]"],
  ADMISSIONS: ["Admissions", "admissions-guidance", "bg-[#FFEDD5] text-[#C2410C]"],
  PANEL_INTERVIEW: ["Panel Interview", "panel-interview", "bg-[#DCFCE7] text-[#166534]"],
  CAREER_GUIDANCE: ["Career Guidance", "volunteers-team-hero", "bg-emerald-50 text-emerald-800"],
  OTHER: ["Volunteering", "community-engagement", "bg-gray-100 text-gray-800"],
};

export const eventCategoryOptions = Object.entries(categories).map(([value, [label]]) => ({
  value,
  label: value === "OTHER" ? "Other" : label,
}));

export function eventPresentation(category: string) {
  const [label, photo, badgeClass] = categories[category] ?? categories.OTHER;
  return { label, imageSrc: `/assets/maatram/photography/${photo}.jpg`, badgeClass };
}
