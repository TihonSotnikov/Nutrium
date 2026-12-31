<script lang="ts">
    import {autosize} from "../../platform/autosize";
    import { onDestroy } from 'svelte';
    import Icon from './Icon.svelte';
    import VoiceRetry from '../shared/VoiceRetry.svelte';
    import VoiceCapture from './VoiceCapture.svelte';
    import { createVoiceTranscription } from '../../runtime/voice-transcription';
    export let text = '';
    export let recording = false;
    export let transcribing = false;
    export let disabled = false;
    export let voice = false;
    export let photos: { url: string }[] = [];
    export let removePhoto: (index: number) => void = () => {};
    export let submit: () => void;
    export let photo: (() => void) | undefined = undefined;
    export let placeholder = 'Например, 200 г творога и банан';
    export let label = 'Опишите еду';
    export let reportError: (message: string) => void;
    let voiceControl: VoiceCapture;
    let levels: number[] = [];
    let waveOffset = 0;
    const transcription = createVoiceTranscription({
        append: (value) => {
            text = [text.trimEnd(), value].filter(Boolean).join('\n');
        },
        setTranscribing: (value) => {
            transcribing = value;
        },
        submit: () => submit(),
    });
    function sendVoice() {
        transcription.setSendAfterSpeech(!!voiceControl?.stop());
    }
    $: if (recording) transcription.startRecording();
    const dictate = transcription.dictate;
    export function stop() {
        transcription.setSendAfterSpeech(false);
        voiceControl?.stop();
    }
    export function cancel() {
        transcription.cancel();
        voiceControl?.cancel();
        recording = false;
    }
    onDestroy(cancel);
</script>

<div class="composer stack" class:recording>
    <VoiceRetry {transcription} {disabled}/>
    {#if photos.length}<div class="thumbs">
            {#each photos as p, i}<div class="thumb">
                    <img src={p.url} alt="Фото еды" /><button
                        aria-label={'Удалить фото ' + (i + 1)}
                        disabled={disabled || recording || transcribing}
                        on:click={() => removePhoto(i)}>×</button
                    >
                </div>{/each}
        </div>{/if}
    <div class="composer-input">
        <div class="composer-text stack" class:covered={recording || transcribing}>
            <label class="composer-label" for="a-composer-input">{label}</label>
            <textarea
                id="a-composer-input"
                aria-label={label}
                {placeholder}
                rows="2"
                maxlength="3000"
                value={text}
                disabled={disabled || recording || transcribing}
                use:autosize={text}
                on:input={(e) => (text = e.currentTarget.value)}
            ></textarea>
        </div>
        <div class="voice-status" role="status">
            {#if recording || transcribing}
                <strong>{recording ? 'Идёт запись голоса' : 'Распознаём речь…'}</strong>
                {#if recording && levels.length}
                    <div class="voice-levels" aria-hidden="true">
                        <div
                            class="voice-level-track"
                            style:transform={'translateX(' + (-100 * waveOffset) / levels.length + '%)'}
                        >
                            {#each levels as level}
                                <span style:transform={'scaleY(' + (0.12 + level * 0.88) + ')'}></span>
                            {/each}
                        </div>
                    </div>
                {/if}
            {/if}
        </div>
    </div>
    <div class="row composer-row">
        {#if recording || transcribing}
            <button class="composer-icon quiet" aria-label="Отменить запись" on:click={cancel}
                ><Icon name="close" size={20} /></button
            >
            <span class="grow"></span>
            {#if recording}
                <button class="composer-icon" aria-label="Остановить" on:click={stop}
                    ><Icon name="stop" size={20} /></button
                >
                <button
                    class="composer-icon primary"
                    type="button"
                    aria-label="Отправить"
                    on:pointerdown|preventDefault
                    on:click|stopPropagation={sendVoice}><Icon name="send" size={21} /></button
                >
            {/if}
        {:else}
            {#if photo}<button class="composer-icon" aria-label="Добавить фото" {disabled} on:click={photo}
                    ><Icon name="camera" size={21} /></button
                >{/if}
        {/if}
        {#if voice}<div hidden={recording || transcribing}>
                <VoiceCapture
                    bind:this={voiceControl}
                    bind:recording
                    bind:levels
                    bind:waveOffset
                    disabled={disabled || transcribing}
                    onAudio={dictate}
                    reportError={(message) => {
                        transcription.setSendAfterSpeech(false);
                        reportError(message);
                    }}
                />
            </div>{/if}
        {#if !recording && !transcribing}
            <span class="grow"></span>
            <button
                class="composer-send primary"
                type="button"
                aria-label="Распознать"
                disabled={disabled || !(text.trim() || photos.length)}
                on:pointerdown|preventDefault
                on:click|stopPropagation={submit}
                ><span>Распознать</span><Icon name="send" size={18} /></button
            >
        {/if}
    </div>
</div>
