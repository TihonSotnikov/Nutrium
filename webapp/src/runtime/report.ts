type Nutrients = Record<'kcal' | 'protein' | 'fat' | 'carbs', number>;
type Highlight =
    | {kind: 'goal_reached' | 'weight_steady' | 'protein_goal' | 'daily_entries'}
    | {kind: 'weight_progress'; change: number}
    | {kind: 'first_report'; count: number};

type Curiosity =
    | {kind: 'frequent'; food: string; count: number}
    | {kind: 'kcal' | 'protein'; food: string; share: number}
    | {kind: 'variety'; count: number};

export type Report = {
    start: string;
    end: string;
    period: number;
    sample?: boolean;
    recorded_total?: Nutrients | null;
    nutrition_summary?: {paired_count: number; actual: Nutrients | null; target: Nutrients | null};
    weight_summary?: {average: number | null; average_change: number | null};
    weight: [string, number][];
    weight_weeks?: [string, number | null][];
    highlight?: Highlight | null;
    curiosity?: Curiosity | null;
};

export const sampleReport: Report = {
    start: '2026-12-14',
    end: '2026-12-20',
    period: 7,
    sample: true,
    highlight: {kind: 'daily_entries'},
    recorded_total: {kcal: 14320, protein: 840, fat: 480, carbs: 1660},
    nutrition_summary: {
        paired_count: 7,
        actual: {kcal: 2046, protein: 120, fat: 69, carbs: 237},
        target: {kcal: 2100, protein: 125, fat: 70, carbs: 243},
    },
    weight: [['2026-12-14', 78.6], ['2026-12-17', 78.3], ['2026-12-20', 78.3]],
    weight_summary: {average: 78.4, average_change: -0.3},
    weight_weeks: [
        ['2026-11-01', 80.4], ['2026-11-08', 80.1], ['2026-11-15', 79.6], ['2026-11-22', 79.7],
        ['2026-11-29', 79.1], ['2026-12-06', 79.0], ['2026-12-13', 78.7], ['2026-12-20', 78.4],
    ],
    curiosity: {kind: 'protein', food: 'Творог', share: 24},
};
