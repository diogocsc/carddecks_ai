# carddecks_ai
AI generation of decks, cards and card images for Relational Games premium users.
Credits-based: premium includes a monthly allowance; extra packs via Stripe.
Providers (text): Cursor, OpenAI, Anthropic, Google. Images: OpenAI, Google.
Keys in ir.config_parameter `carddecks_ai.<provider>_api_key`, never in code.

## AI badge (IA/AI)

Flags set automatically on every AI generation: `deck.ai_generated`
(deck generated), `deck.ai_cover_generated` (cover image),
`card.ai_generated` (card text), `card.ai_image_generated` (card image).
Badge "IA" (PT) / "AI" (EN), tooltip saying exactly what was made with AI,
shown on listing (featured + grid), deck card, deck page (+ notes for
AI cover / AI cards in a manual deck), preview cards, game, audio playlist
and deck edit. Backfill for existing content runs in the 16.0.1.5.0
migration and can be re-run from Card Decks AI > AI Generations >
"Backfill AI flags": evidence only from done generations in the log
(kind deck/cover, card_image with card) plus the known AI decks
"Passagem de Ano" and "Descobre o teu Propósito" (matched by name).
Limitation: a deck-generation log entry marks all cards currently in that
deck; extra-cards generations mark nothing (log does not say which cards).
Re-run: Card Decks AI > "Backfill AI flags" menu (admin only; the list
header button only appears with a record selected, which is standard
Odoo list behaviour). Deck page notes (deck/cover/cards created with AI)
show whenever the flags are set, including fully-AI decks.

## Credit packs / Stripe payment methods
Checkout Session is created WITHOUT `payment_method_types` (dynamic
payment methods): Stripe shows what is enabled in the Dashboard
(Settings > Payments > Payment methods) and eligible for EUR/PT --
card, Apple Pay/Google Pay/Link, MB WAY, PayPal. Delayed methods
(Multibanco, SEPA Direct Debit, bank transfer) are excluded per
session via `excluded_payment_method_types` because they settle
asynchronously and this module has no webhook handler; credits only
land on `payment_status == 'paid'` in `/ai/credits/success`.
To offer Multibanco/SEPA later: implement
`checkout.session.async_payment_succeeded` webhook first, then remove
the exclusion.

## Print-shop PDF export
`/deck/<id>/print-pdf` (alias `/my/deck/<id>/print-pdf`): any
registered user may export any deck visible to them in the /decks
listing (public + approved, including premium and for-sale decks),
free of credits. Private/unapproved decks: owner/admin only.
Visitors are redirected to login and back to the PDF. Entry points:
PDF icon on each listing card (featured + grid), button on the deck
page, My Decks and the deck editor.
Every successful export is logged (user, deck, date/time, language,
crop marks, card count; owner/admin included, refused attempts not
logged) in Card Decks AI > PDF Downloads, admin only, with
user/deck/date filters and grouping.
