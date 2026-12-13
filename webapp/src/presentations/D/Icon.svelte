<script lang="ts">
    const paths = {
        back: 'M20 12H4m7-7-7 7 7 7',
        previous: 'm15 6-6 6 6 6',
        next: 'm9 6 6 6-6 6',
        today: 'M3 9h18M7 3v4m10-4v4M5 5h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2Z M11 14h2m-1-1v2',
        calendar: 'M3 9h18M7 3v4m10-4v4M5 5h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2Z M8 14h2m4 0h2m-8 3h2',
        tune: 'M4 6h4m4 0h8M4 12h10m4 0h2M4 18h3m4 0h9M8 4h4v4H8z M14 10h4v4h-4z M7 16h4v4H7z',
        feedback: 'M5 4h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-6l-4 3v-3H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Z M7 9h10m-10 4h6',
        diary: 'M6 3h12a2 2 0 0 1 2 2v16H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Z M8 3v18m3-13h6m-6 4h4',
        stats: 'M4 4v15a1 1 0 0 0 1 1h15M8 14l4-5 4 2 4-6m-4 0h4v4',
        add: 'M12 5v14M5 12h14',
        close: 'm6 6 12 12M18 6 6 18',
        edit: 'm4 20 4-.8L20 7l-4-4L4 15zM13 6l4 4',
        camera: 'M3 7h4l2-3h6l2 3h4v13H3Z M16 13a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z',
        gallery: 'M3 17l6-6 4 4 3-3 5 5 M6 3h12a3 3 0 0 1 3 3v12a3 3 0 0 1-3 3H6a3 3 0 0 1-3-3V6a3 3 0 0 1 3-3Z M10 8a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0Z',
        plate: 'M15.4 4.7A8 8 0 1 0 20 12M16 3v6m-3-3h6',
        send: 'M12 20V4m-6 6 6-6 6 6',
        stop: 'M7 7h10v10H7z',
        scale: 'M5 4h14l2 5-2 12H5L3 9z M8 10a4 4 0 0 1 8 0 M12 10l2-2',
        meal: 'M4 3v5a3 3 0 0 0 6 0V3M7 3v18M19 3c-3 1-4 4-4 9h4m0-9v18',
        report: 'M6 3h8l4 4v14H6z M14 3v5h4M9 16v2m3-4v4m3-7v7',
    };
    export let name: keyof typeof paths;
    export let size = 22;
</script>

<svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <path d={paths[name]}/>
</svg>
