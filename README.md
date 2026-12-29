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
