<script lang="ts">
    export let name:
        | 'back'
        | 'next'
        | 'plus'
        | 'close'
        | 'calendar'
        | 'today'
        | 'settings'
        | 'feedback'
        | 'diary'
        | 'stats'
        | 'weight'
        | 'edit'
        | 'plate'
        | 'camera'
        | 'voice'
        | 'send'
        | 'stop';
    export let size = 22;
    const paths = {
        back: 'm12 6-6 6 6 6M6 12h12',
        next: 'm12 6 6 6-6 6m6-6H6',
        plus: 'M12 5v14M5 12h14',
        close: 'm6 6 12 12M6 18 18 6',
        calendar: 'M4 5h16v15H4zM4 10h16M8 3v4m8-4v4m-8 7h2m4 0h2m-8 3h2',
        today: 'M4 5h16v15H4zM4 10h16M8 3v4m8-4v4m-6 7h4v3h-4z',
        settings: 'M4 7h4m4 0h8M4 17h8m4 0h4M8 4h4v6H8zm4 10h4v6h-4z',
        feedback: 'M3 4h18v13h-7l-5 4v-4H3zm5 5h8m-8 4h5',
        diary: 'M5 3h14v18H5zm4 0v18m3-12h4m-4 4h4',
        stats: 'M3 3v18h18M7 17v-3m5 3V9m5 8V5',
        weight: 'M4 4h16v16H4zm4 6a4 4 0 0 1 8 0m-4 2 2-4',
        edit: 'm14 5 5 5m-2-8 5 5-12 12-6 1 1-6z',
        plate: 'M4 4v7m3-7v7m3-7v7a3 3 0 0 1-6 0m3 3v7M19 4c-4 1-5 5-5 10h5m0-10v17',
        camera: 'M3 7h5l2-3h4l2 3h5v13H3zm13 6a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z',
        voice: 'M9 5a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0zm-3 6a6 6 0 0 0 12 0m-6 6v4m-4 0h8',
        send: 'M4 12h15m-6-6 6 6-6 6',
        stop: 'M6 6h12v12H6z',
    };
</script>

<svg
    width={size}
    height={size}
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    stroke-width="1.85"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
>
    <path d={paths[name]} />
</svg>
