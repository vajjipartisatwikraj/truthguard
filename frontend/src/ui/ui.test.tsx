import { useState } from 'react';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Dialog, Field, StatusBadge, STATUS_META, Tabs, TextField, type AnswerStatus } from '.';

describe('StatusBadge', () => {
  it('names every status in words, not by colour alone', () => {
    for (const status of Object.keys(STATUS_META) as AnswerStatus[]) {
      const { unmount } = render(<StatusBadge status={status} />);
      expect(screen.getByText(STATUS_META[status].label)).toBeInTheDocument();
      unmount();
    }
  });
});

describe('Field', () => {
  it('connects the label, the hint and the error to the control', () => {
    render(<Field label="Reason" error="Too short"><TextField /></Field>);
    const input = screen.getByLabelText('Reason');
    expect(input).toHaveAttribute('aria-invalid', 'true');
    expect(input).toHaveAccessibleDescription('Too short');
  });
});

describe('Tabs', () => {
  function Demo() {
    const [v, setV] = useState('a');
    return <Tabs label="Sections" value={v} onChange={setV} tabs={[{ value: 'a', label: 'One' }, { value: 'b', label: 'Two' }]} />;
  }
  it('moves with the arrow keys and marks the selected tab', async () => {
    render(<Demo />);
    const one = screen.getByRole('tab', { name: 'One' });
    one.focus();
    await userEvent.keyboard('{ArrowRight}');
    expect(screen.getByRole('tab', { name: 'Two' })).toHaveAttribute('aria-selected', 'true');
    expect(one).toHaveAttribute('aria-selected', 'false');
  });
});

describe('Dialog', () => {
  it('closes on Escape and returns focus to the button that opened it', async () => {
    function Demo() {
      const [open, setOpen] = useState(false);
      return (<><button onClick={() => setOpen(true)}>Open</button><Dialog open={open} onClose={() => setOpen(false)} title="Hello"><button>Inside</button></Dialog></>);
    }
    render(<Demo />);
    const opener = screen.getByRole('button', { name: 'Open' });
    await userEvent.click(opener);
    expect(screen.getByRole('dialog', { name: 'Hello' })).toBeInTheDocument();
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(opener).toHaveFocus();
  });
});
