<script lang="ts">
    import { dialogFocus } from './dialog-focus';
    import Icon from './Icon.svelte';
    import { onMount, onDestroy } from 'svelte';
    import { createCamera } from '../../platform/camera';
    export let close: () => void;
    export let captured: (file: File) => void;
    export let nativeCamera: () => void;
    export let gallery: () => void;

    const camera = createCamera();
    const state = camera.state;
    const { attachVideo, start, setZoom, updateFrame, takePhoto, retake, openExternal } = camera;
    $: ({
        devices,
        activeId,
        zoomRange,
        zoom,
        videoWidth,
        videoHeight,
        zoomBusy,
        loading,
        ready,
        shooting,
        error,
        photo,
        previewUrl,
    } = $state);
    let viewWidth = 0,
        viewHeight = 0;
    $: frameWidth =
        videoWidth && videoHeight ? Math.min(viewWidth, (viewHeight * videoWidth) / videoHeight) : 0;
    $: frameHeight = videoWidth ? (frameWidth * videoHeight) / videoWidth : 0;
    onMount(() => {
        void start();
    });
    onDestroy(camera.destroy);
</script>

<div class="food-camera" use:dialogFocus={close} role="dialog" aria-modal="true" aria-label="Камера">
    <div class="camera-top">
        <button class="camera-icon" aria-label="Закрыть камеру" on:click={close}>
            <Icon name="close" />
        </button>
        <h2>{photo ? 'Проверка фото' : 'Камера'}</h2>
        <span class="camera-icon-spacer"></span>
    </div>
    <div class="camera-view" bind:clientWidth={viewWidth} bind:clientHeight={viewHeight}>
        <div
            class="camera-frame"
            class:invisible={!ready || !!photo}
            style:width={frameWidth + 'px'}
            style:height={frameHeight + 'px'}
        >
            <video
                use:attachVideo
                autoplay
                muted
                playsinline
                style:transform={'scale(' + (zoomRange ? 1 : zoom) + ')'}
                on:loadedmetadata={updateFrame}
                on:resize={updateFrame}
            ></video>
        </div>
        {#if photo}
            <img src={previewUrl} alt="Сделанное фото" />
        {:else if loading}
            <div class="camera-message" role="status"><span class="spinner"></span>Открываем камеру…</div>
        {:else if !ready}
            <div class="camera-message">
                <svg
                    width="36"
                    height="36"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    stroke-width="1.5"
                    stroke-linejoin="round"
                    ><path d="M3 7h4l2-3h6l2 3h4v13H3Z" /><circle cx="12" cy="13" r="4" /></svg
                >
                <p>{error}</p>
                <button class="camera-secondary" on:click={() => start(activeId || undefined)}
                    >Повторить</button
                >
            </div>
        {/if}
    </div>
    <div class="camera-controls">
        {#if photo}
            <div class="camera-review">
                <button class="camera-secondary" on:click={retake}>Переснять</button><button
                    class="primary"
                    on:click={() => {
                        if (photo) captured(photo);
                    }}>Использовать фото</button
                >
            </div>
        {:else}
            {#if ready}
                <p class="camera-hint">Наведите камеру на блюдо или этикетку</p>
                <label class="camera-zoom"
                    ><span>{zoom.toLocaleString('ru-RU', { maximumFractionDigits: 1 })}×</span><input
                        aria-label="Приближение"
                        type="range"
                        min={zoomRange?.min ?? 1}
                        max={zoomRange?.max ?? 3}
                        step={zoomRange?.step || 0.1}
                        value={zoom}
                        disabled={zoomBusy || shooting}
                        on:input={(e) => {
                            if (!zoomRange) setZoom(Number(e.currentTarget.value));
                        }}
                        on:change={(e) => {
                            if (zoomRange) setZoom(Number(e.currentTarget.value));
                        }}
                    /></label
                >
                {#if error}<small class="camera-hint" role="alert">{error}</small>{/if}
            {/if}
            <div class="camera-actions">
                <button
                    class="camera-icon"
                    aria-label="Выбрать из галереи"
                    on:click={() => openExternal(gallery)}
                >
                    <svg
                        width="24"
                        height="24"
                        viewBox="0 0 24 24"
                        fill="none"
                        stroke="currentColor"
                        stroke-width="1.7"
                        stroke-linecap="round"
                        stroke-linejoin="round"
                        ><rect x="3" y="3" width="18" height="18" rx="3" /><circle
                            cx="8.5"
                            cy="8.5"
                            r="1.5"
                        /><path d="m3 17 6-6 4 4 3-3 5 5" /></svg
                    >
                </button>
                <button
                    class="camera-shutter"
                    aria-label="Сделать снимок"
                    disabled={!ready || loading || shooting || zoomBusy}
                    on:click={takePhoto}><span></span></button
                >
                {#if devices.length > 1 && ready}
                    <button
                        class="camera-icon"
                        aria-label="Переключить камеру"
                        disabled={shooting || zoomBusy}
                        on:click={() =>
                            start(
                                devices[
                                    (devices.findIndex((d) => d.deviceId === activeId) + 1) % devices.length
                                ].deviceId,
                            )}
                    >
                        <svg
                            width="24"
                            height="24"
                            viewBox="0 0 24 24"
                            fill="none"
                            stroke="currentColor"
                            stroke-width="1.7"
                            stroke-linecap="round"
                            stroke-linejoin="round"
                            ><path d="M20 8h-4V4M20 8a9 9 0 0 0-15-1M4 16h4v4M4 16a9 9 0 0 0 15 1" /></svg
                        >
                    </button>
                {:else}<span class="camera-icon-spacer"></span>{/if}
            </div>
            <button class="camera-native" on:click={() => openExternal(nativeCamera)}
                >Открыть системную камеру</button
            >
        {/if}
    </div>
</div>

<style>
    .food-camera {
        position: fixed;
        inset: 0;
        z-index: 30;
        background: var(--ink);
        color: var(--panel);
        display: flex;
        flex-direction: column;
        padding: calc(10px + var(--safe-top)) max(16px, var(--safe-right)) calc(12px + var(--safe-bottom))
            max(16px, var(--safe-left));
        gap: 12px;
        overflow: auto;
        overscroll-behavior: contain;
    }
    .camera-top,
    .camera-controls {
        width: 100%;
        max-width: 620px;
        margin-inline: auto;
        flex: none;
    }
    .camera-top {
        display: grid;
        grid-template-columns: 44px 1fr 44px;
        align-items: center;
        text-align: center;
        gap: 8px;
    }
    .camera-top h2 {
        margin: 0;
        font-size: 19px;
        color: #fff;
    }
    .camera-icon,
    .camera-icon-spacer {
        width: 44px;
        height: 44px;
        flex: none;
    }
    .camera-icon {
        display: grid;
        place-items: center;
        padding: 0;
        border: 1px solid var(--panel);
        background: #ffffff0d;
        color: var(--panel);
        border-radius: 6px;
        box-shadow: 2px 2px var(--panel);
    }
    .camera-view {
        position: relative;
        min-height: 120px;
        flex: 1;
        display: grid;
        place-items: center;
        overflow: hidden;
        border-radius: 8px;
        background: #110d16;
        border: 1px solid #fffdf680;
        width: 100%;
        max-width: 620px;
        margin-inline: auto;
    }
    .camera-frame {
        position: relative;
        overflow: hidden;
        flex: none;
    }
    .camera-view video,
    .camera-view img {
        position: absolute;
        inset: 0;
        width: 100%;
        height: 100%;
        object-fit: contain;
    }
    .invisible {
        visibility: hidden;
    }
    .camera-message {
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: 12px;
        max-width: 290px;
        text-align: center;
        padding: 16px;
        color: #e9e0d1;
        font-size: 14px;
    }
    .camera-message p {
        margin: 0;
    }
    .camera-message .spinner {
        margin: 0;
        color: var(--accent);
    }
    .camera-hint {
        margin: 0;
        text-align: center;
        font-size: 13px;
        color: #e9e0d1;
    }
    .camera-controls {
        display: flex;
        flex-direction: column;
        gap: 12px;
    }
    .camera-actions {
        display: grid;
        grid-template-columns: 44px 76px 44px;
        justify-content: space-between;
        align-items: center;
        padding-inline: clamp(12px, 10vw, 64px);
    }
    .camera-shutter {
        display: grid;
        place-items: center;
        width: 76px;
        height: 76px;
        padding: 5px;
        border: 2px solid #fff;
        background: transparent;
        border-radius: 12px;
    }
    .camera-shutter span {
        width: 100%;
        height: 100%;
        border-radius: 6px;
        background: var(--accent);
    }
    .camera-shutter:active span {
        background: var(--weight);
    }
    .camera-zoom {
        display: flex;
        flex-direction: row;
        align-items: center;
        gap: 12px;
        background: #ffffff0d;
        border-radius: 12px;
        padding: 5px 12px;
        color: #fff;
    }
    .camera-zoom span {
        min-width: 42px;
        font-variant-numeric: tabular-nums;
    }
    .camera-zoom input {
        padding: 0;
        min-height: 32px;
        accent-color: var(--accent);
        background: transparent;
        border: 0;
    }
    .camera-secondary,
    .camera-native {
        background: transparent;
        color: #fff;
        border-color: #ffffff30;
        font-size: 14px;
    }
    .camera-native {
        border: 0;
        color: #e9e0d1;
        min-height: 40px;
        padding: 6px;
    }
    .camera-review {
        display: grid;
        grid-template-columns: minmax(0, 1fr) minmax(0, 1.5fr);
        gap: 10px;
    }
    .camera-review .primary {
        color: var(--ink);
    }
</style>
