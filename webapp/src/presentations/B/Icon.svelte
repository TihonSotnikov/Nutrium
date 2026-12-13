<script lang="ts">
    const paths = {
        diary:'M5 3h14v18H5zM9 8h6m-6 4h6m-6 4h3',
        stats:'M4 3v17h17M8 16v-4h2v4zM13 16V9h2v7zM18 16V5h2v11z',
        settings:'M4 6h6m4 0h6M4 12h10m4 0h2M4 18h2m4 0h10M10 4h4v4h-4zM14 10h4v4h-4zM6 16h4v4H6z',
        feedback:'M4 4h16v13h-7l-4 4v-4H4zM8 9h8m-8 4h5',
        left:'m14 6-6 6 6 6',
        right:'m10 6 6 6-6 6',
        back:'M20 12H4m7-7-7 7 7 7',
        plus:'M12 5v14M5 12h14',
        close:'m6 6 12 12M18 6 6 18',
        today:'M8 12H3m0 0 4-4m-4 4 4 4M10 5h10v14H10',
        calendar:'M4 6h16v14H4zM4 10h16M8 3v5m8-5v5m-8 6h2m4 0h2',
        scale:'M4 4h16v16H4zM7 11a5 5 0 0 1 10 0H7zm5 0 2-3',
        pencil:'m4 16 11-11 4 4L8 20H4zm9-9 4 4',
        camera:'M3 7h4l2-3h6l2 3h4v13H3zM16 13a4 4 0 1 1-8 0 4 4 0 0 1 8 0z',
        gallery:'M3 3h18v18H3zM3 17l6-6 4 4 3-3 5 5M8 8h2',
        microphone:'M9 3h6v11H9zM5 10v2a7 7 0 0 0 14 0v-2m-7 9v3m-4 0h8',
        send:'M12 20V4m-7 7 7-7 7 7',
        stop:'M6 6h12v12H6z',
    };
    export let name:keyof typeof paths;
    export let size=22;
</script>

<svg aria-hidden="true" focusable="false" width={size} height={size} viewBox="0 0 24 24"
    fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="square" stroke-linejoin="miter">
    <path d={paths[name]}/>
</svg>
