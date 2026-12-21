export type DateChoice = {
    label: string;
    value: string;
    initial: string;
    min: string;
    max: string;
    confirmLabel: string;
    change: (date: string) => void;
    trigger: HTMLButtonElement;
};

export const openDatePickerKey = Symbol('openDatePicker');
