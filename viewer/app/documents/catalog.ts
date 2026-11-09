export type DocumentMetadata = {
  edition_id: string;
  kind: "principal" | "amendment";
  issuer: string;
  notification_number: string;
  notification_date: string;
  gazette_date: string | null;
  first_academic_year: number;
  sha256: string;
  locator: string;
  source_url: string;
  snapshot_url: string;
  source_format: "pdf" | "html";
  review_status: "reviewed";
};

export const notes: Record<string, { title: string; english: string; hindi: string }> = {
  "ugc-odl-online-2020": {
    title: "2020 principal regulation",
    english: "The principal regulation covers open and distance learning and online programmes. The reviewed Regulation 3 timeline starts here.",
    hindi: "मूल विनियम मुक्त और दूरस्थ शिक्षा तथा ऑनलाइन कार्यक्रमों पर लागू है। विनियम 3 की समीक्षित समयरेखा यहीं से शुरू होती है।",
  },
  "ugc-odl-online-2021": {
    title: "2021 first amendment",
    english: "The first amendment replaces three provisos in the reviewed Regulation 3 timeline.",
    hindi: "पहला संशोधन विनियम 3 की समीक्षित समयरेखा में तीन परंतुकों को बदलता है।",
  },
  "ugc-odl-online-2022": {
    title: "2022 second amendment",
    english: "The reviewed timeline records no replacement of the four tracked Regulation 3 provisions in this edition.",
    hindi: "इस संस्करण में विनियम 3 के चार चिह्नित प्रावधानों में कोई बदलाव समीक्षित समयरेखा में दर्ज नहीं है।",
  },
  "ugc-odl-online-2024": {
    title: "2024 third amendment",
    english: "The third amendment replaces three tracked Regulation 3 provisos. The replacement wording includes a condition about further UGC notice.",
    hindi: "तीसरा संशोधन विनियम 3 के तीन चिह्नित परंतुकों को बदलता है। संशोधित पाठ में यूजीसी की आगामी सूचना से जुड़ी शर्त है।",
  },
};
