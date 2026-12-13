# Telegram adapter

This guide describes the existing chat adapter and historical verification, not the future Mini App interface. See the [Mini App UX specification](miniapp-ux.md) for approved future requirements and historical references.

## Message delivery

The private chat accepts actions for the delivered message ID and revision. The application
commits food, weight and feedback before sending acknowledgements. A passive acknowledgement
leaves the current keyboard intact. A replacement retires the previous message after Telegram
acknowledges the new one. If Telegram refuses deletion, the worker tries to remove the old
keyboard. When a replacement has an unknown outcome, a subsequent interaction can recover the
active screen.

`/menu` redisplays the current screen. `/start` requests a fresh main menu for an onboarded
user with diary access, or opens the first-run or access flow as applicable. It cancels the
directly active draft, including one beneath the voice-processing screen. Saved first-run
answers remain available for continuation. Feedback returns to the originating screen or
its parent when the originating draft has closed. Recovery uses a separate plain-text menu,
and the native `/start` command is registered for private chats. The recovery path cancels an
abandoned unconfirmed operation and distinguishes emergency delivery from ordinary delivery.
See historical feedback section 2.4 via the [historical references](miniapp-ux.md#historical-references).

Model results are checked against the originating draft or questionnaire version and the account
generation. A processing screen uses the same message and keyboard while its phrase rotates
every three seconds. The worker stops editing when the job finishes or the user navigates away.
The next screen replaces the processing message on completion, failure or accepted cancellation.

## Delivery and recovery regressions

Preserve the active keyboard until replacement delivery succeeds. Distinguish committed feedback and recognition results from successful screen delivery. Make recovery independent of the failed view; stale controls must not repeat a completed operation. Explicit saved-meal renames must preserve the remaining meal data. The original pilot incident records are retained privately.

## Bot API and input handling

The adapter uses Rich HTML headings, borderless tables, disclosure blocks and photos with styled inline keyboards. The lockfile pins aiogram 3.34.0. If Telegram rejects a Rich Message, the adapter attempts an ordinary message or photo caption. If both attempts are rejected for an eligible interactive diary screen, it delivers a short independent recovery menu with food input and feedback controls. Notification callbacks encode a compact action index and all callback payloads are bounded to 64 UTF-8 bytes. The original loop is documented in historical feedback section 2.1 (see [historical references](miniapp-ux.md#historical-references)). An uncertain send outcome bypasses the format fallback. Telegram clients control wrapping and layout. [Rich HTML](https://core.telegram.org/bots/api#rich-html-style) · [Inline buttons](https://core.telegram.org/bots/api#inlinekeyboardbutton)

The adapter buffers photo albums in memory over a short quiet period and flushes them before handling later navigation in the same chat. A restart during collection may require resending the album. An active food draft can accept an uncaptioned nutrition-label photo. The application rejects inputs over its image count or size limits with an error. [Model routes](product.md#model-routes)

## Verification

Run the offline payload and transport regression tests.

```sh
uv run --locked pytest -q tests/test_pilot_ux.py tests/test_transports.py tests/test_telegram_redesign.py
```

The fixtures cover payload structure, callbacks, fallback and delivery flows. Earlier Bot API probes recorded acceptance of native tables, a welcome photo, a disclosure block and edits to a processing message. Client verification uses an isolated test bot. Check message replacement, removal of obsolete controls, chart media and report delivery, and inspect rendering on Android and iOS in both themes, including narrow chats with the keyboard open and larger text.

For existing bot regressions, general smoke cases include barcode lookup with `4670025410090`, a multipart photo album, a repeated confirmation tap, and a saved dish recorded in one tap. The next Mini App implementation follows its own [UX specification](miniapp-ux.md) and acceptance scenarios. Live provider checks require a separate allowlisted real-mode test environment. [Local and live test setup](../DEPLOY.md#local-telegram-testing)
