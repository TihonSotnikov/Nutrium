<script lang="ts">
    import {onDestroy} from 'svelte';
    import {bannerEnter,bannerExit,swipeBanner} from '../motion/banner';
    import type {RendererRuntime} from './contract';
    import type {Food} from './state';

    export let runtime: RendererRuntime;
    export let duration = 280;
    export let hideOffer = false;
    export let overDialog = false;

    const {toast,toastError,offerBanner,busy,pausedRecognition,recognitionInterrupted,connectionWaiting,feedback}=runtime.state;
    const {dismissOffer,answerOffer,perform}=runtime.actions;
    type Notice = {kind: 'toast'; message: string; error: boolean}
        | {kind: 'sending'}
        | {kind: 'offer'; id: string; food: Food};
    let active: Notice | null;
    let shown: Notice | null = null;
    let sending = false;
    let timer: number | undefined;
    // Keep the editor mounted until the server accepts the request.
    $: {
        clearTimeout(timer);
        sending = false;
        if ($pausedRecognition && !$recognitionInterrupted && !$connectionWaiting && !$feedback) {
            timer = window.setTimeout(() => sending = true, 350);
        }
    }
    onDestroy(() => clearTimeout(timer));
    $: active=$toast ? {kind:'toast',message:$toast,error:$toastError}
        : sending ? {kind:'sending'}
        : !hideOffer && $offerBanner ? {kind:'offer',...$offerBanner} : null;
    // Keep the last content during dismissal. Replacements reuse the surface.
    $: if(active)shown=active;
</script>

{#if active && shown}
    <div class="app-banner" class:offer-banner={shown.kind==='offer'}
        class:sending={shown.kind==='sending'}
        class:banner-error={shown.kind==='toast' && shown.error}
        class:over-dialog={shown.kind==='toast' && overDialog}
        role={shown.kind==='offer' ? 'group' : undefined}
        aria-label={shown.kind==='offer' ? 'Предложение сохранить блюдо' : undefined}
        in:bannerEnter={{duration}} out:bannerExit={{duration}}>
        {#if shown.kind==='sending'}
            <strong role="status"><span class="spinner" aria-hidden="true"></span>Отправляем…</strong>
        {:else if shown.kind==='toast'}
            {#key shown.message}
                <button class="banner-message" tabindex={overDialog ? -1 : undefined}
                    aria-label="Скрыть уведомление" use:swipeBanner={()=>($toast='')}>
                    <span role={shown.error ? 'alert' : 'status'}>{shown.message}</span><span aria-hidden="true">×</span>
                </button>
            {/key}
        {:else}
            {@const offer=shown}
            {#key offer.id}
                <button class="banner-message" aria-label="Скрыть предложение" disabled={$busy}
                    use:swipeBanner={()=>dismissOffer(offer.id)}>
                    <span><strong>Часто записываете это блюдо?</strong><small>Сохранить «{offer.food.name}» для быстрого добавления?</small></span><span aria-hidden="true">×</span>
                </button>
                <div class="row banner-actions">
                    <button class="grow" disabled={$busy} on:click={()=>perform(()=>answerOffer(offer.id,false))}>Не добавлять</button>
                    <button class="grow primary" disabled={$busy} on:click={()=>perform(()=>answerOffer(offer.id,true))}>Добавить</button>
                </div>
            {/key}
        {/if}
    </div>
{/if}

<style>
    .app-banner.sending {
        width: fit-content;
        max-width: calc(100% - var(--safe-left) - var(--safe-right) - 7rem);
        pointer-events: none;
    }
    .sending strong {
        display: flex;
        align-items: center;
        gap: 8px;
        padding: 10px 14px;
        font-size: .9rem;
        overflow-wrap: anywhere;
    }
    .sending .spinner {
        flex: none;
        margin: 0;
        width: 1.15em;
        height: 1.15em;
        border: 2px solid currentColor;
        border-top-color: transparent;
    }
</style>
