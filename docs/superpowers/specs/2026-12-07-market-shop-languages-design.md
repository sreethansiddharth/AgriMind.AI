# Market prices, Buy inputs and languages

Date: 2026-12-07. The owner chose: pay on delivery, no pesticides, Gemini translation with saved results.

## Market prices (PRD 5.4)

- Source: data.gov.in daily mandi prices (resource 9ef84268-d588-465a-a308-a864a43d0070), INR per quintal.
- The whole daily snapshot is downloaded in the background and stored; filtering happens here, so no dependency on the API's filter syntax.
  Stored days build up the trend history the API does not keep.
- Prices by commodity and place, market comparison, approximate distance (district centre), trend, watch alerts, source and date.
- No price forecast: there is not enough history to evaluate one.
- A farmer's page view never waits for the government API.
- Own key: `AGRIMIND_DATA_GOV_API_KEY`. Without it the public sample key is used and the page says the data is limited.

## Buy inputs (PRD 5.11)

- Sellers apply; an admin approves, rejects or suspends them (audited).
- Categories: seeds, fertiliser, organic inputs, tools, irrigation. Pesticides are refused by name and can be removed by an admin.
- Cart, checkout, one order per seller, cash on delivery only; AgriMind handles no money.
- Stock is taken when the order is placed and returned on cancel or reject. A repeated checkout request does not order twice.
- placed -> accepted -> shipped -> delivered; buyer may cancel before shipping; seller may reject or cancel before delivery.
- Reviews after delivery, listing reports, notifications, data export.

## Languages

- The server holds the language list (about 130) and a saved translation per (language, text).
- The browser translates the text on screen: text and placeholder/title/aria-label attributes, including text that appears later.
- Numbers are replaced by placeholders before translation and must come back unchanged, or the English text is kept.
- Text marked `translate="no"` (names, addresses, messages, chat) and anything with an email or phone number is never sent.
- If Gemini is unavailable the page stays in English.

## Not done

Online payment, delivery tracking, price forecasting, markets outside India, human review of translations.
