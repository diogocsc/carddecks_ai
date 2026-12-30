# carddecks_ai
AI generation of decks, cards and card images for Relational Games premium users.
Credits-based: generation debits the platform credit balance owned by
carddecks_marketplace (this module depends on it since 16.0.1.44.0).
Providers (text): Cursor, OpenAI, Anthropic, Google. Images: OpenAI, Google.
Keys in ir.config_parameter `carddecks_ai.<provider>_api_key`, never in code.

## AI badge (IA/AI)

Flags set automatically on every AI generation: `deck.ai_generated`
(deck generated), `deck.ai_cover_generated` (cover image),
`card.ai_generated` (card text), `card.ai_image_generated` (card image).
Badge "IA" (PT) / "AI" (EN), tooltip saying exactly what was made with AI,
shown on listing (featured + grid), deck card, deck page (+ notes for
AI cover / AI cards in a manual deck), preview cards, game, audio playlist
and deck edit. (The one-off "Backfill AI flags" menu/action/button
that marked pre-existing content was removed in 16.0.1.45.0; flags
are set automatically on every new generation.)

## Credits
Moved to `carddecks_marketplace` in 16.0.1.44.0 (credits are the
platform currency, not AI): account/saldo/moves, Stripe packs,
`/credits` page (legacy `/ai/credits` still works), premium monthly
allowance and backend Credit Accounts. Upgrade both together:
`./upgrade_module.sh carddecks_marketplace carddecks_ai`
(marketplace first by dependency; balances preserved).

## Print-shop PDF export
Moved to the `carddecks_print` module in 16.0.1.42.0 (it has
nothing to do with AI). There is deliberately no dependency
between the two modules. Swap sequence per environment: install
`carddecks_print` first (brief duplicate PDF badges/menus while
both define them; same models, table and `card_back_*` columns,
so the download log is untouched), then upgrade `carddecks_ai`
to 16.0.1.42.0, whose pre-migrate deletes this module's stale
PDF views/actions/menus/rules/ACLs. Backend menus are then under
Card Decks Print, not Card Decks AI. Full sequence in the
`carddecks_print` README.
