<script lang="ts">
    const paths = {
        back:'m15 5-7 7 7 7',
        next:'m9 5 7 7-7 7',
        today:'M4 10a8 8 0 1 1 1 7M4 4v6h6m2-3v5l3 2',
        calendar:'M7 3v4m10-4v4M3 9h18M5 5h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2Z',
        edit:'m14 6 4 4M5 15 16 4a2.8 2.8 0 0 1 4 4L9 19l-5 1Z',
        diary:'M6 3h12a2 2 0 0 1 2 2v15H6a3 3 0 0 1-3-3V6a3 3 0 0 1 3-3Zm-3 14a3 3 0 0 1 3-3h14M8 7h7m-7 3h4',
        stats:'M4 4v15h16M8 14l4-4 3 2 5-6',
        plus:'M12 5v14M5 12h14',
        close:'m6 6 12 12M18 6 6 18',
        feedback:'M20 5H4v12h5l4 4v-4h7zM7 9h10M7 13h7',
        info:'M12 11v5m0-8h.01M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0Z',
        settings:'M10 2h4l.6 2.9 1.8 1.1 2.8-.9 2 3.5-2.2 2v2.8l2.2 2-2 3.5-2.8-.9-1.8 1.1L14 22h-4l-.6-2.9-1.8-1.1-2.8.9-2-3.5 2.2-2v-2.8l-2.2-2 2-3.5 2.8.9 1.8-1.1L10 2Zm5.3 10a3.3 3.3 0 1 0-6.6 0 3.3 3.3 0 0 0 6.6 0Z',
        meal:'M4 3v6a3 3 0 0 0 6 0V3M7 3v18M19 3c-3 3-4 6-4 9h4v9',
        weight:'M4 5h16l1 14H3L4 5Zm4 7a4 4 0 0 1 8 0m-4 0 2-2',
        saved:'M6 3h12v18l-6-4-6 4z',
        send:'M12 19V5m-6 6 6-6 6 6',
    };

    export let name: keyof typeof paths;
    export let size = 22;
</script>

<svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <path d={paths[name]}/>
</svg>
