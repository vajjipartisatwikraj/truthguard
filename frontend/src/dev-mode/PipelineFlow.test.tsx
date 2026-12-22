import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { PipelineFlow, type FlowNode } from './PipelineFlow';

const nodes: FlowNode[] = [
  { key: 'a', title: 'Read the question', state: 'ok', ms: 3 },
  { key: 'b', title: 'Find the rule', state: 'running' },
  { key: 'c', title: 'Decide', state: 'pending' },
];

describe('PipelineFlow', () => {
  it('says what state each step is in, in words', () => {
    render(<PipelineFlow label="Ask" nodes={nodes} selected={1} onSelect={() => undefined} />);
    expect(screen.getByRole('button', { name: /read the question.*done/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /find the rule.*running/i })).toHaveAttribute('aria-current', 'step');
    expect(screen.getByRole('button', { name: /decide.*not reached/i })).toBeInTheDocument();
  });

  it('puts each step in its agent section and numbers it by its place in the run', () => {
    const grouped: FlowNode[] = [
      { key: 'a', title: 'Read the question', state: 'ok', group: 'analyzer' },
      { key: 'b', title: 'Find the rule', state: 'ok', group: 'retriever' },
      { key: 'c', title: 'Check a claim', state: 'running', group: 'critic' },
      { key: 'd', title: 'Check dates', state: 'pending', group: 'critic' },
    ];
    const groups = [{ key: 'analyzer', title: 'Analyzer' }, { key: 'retriever', title: 'Retriever' }, { key: 'critic', title: 'Critic' }, { key: 'resolver', title: 'Resolver' }];
    render(<PipelineFlow label="Ask" nodes={grouped} groups={groups} selected={null} onSelect={() => undefined} />);
    const critic = within(screen.getByRole('region', { name: 'Critic' }));
    expect(critic.getAllByRole('button')).toHaveLength(2);
    expect(critic.getByRole('button', { name: /check dates/i })).toHaveTextContent('4');
    expect(within(screen.getByRole('region', { name: 'Resolver' })).queryAllByRole('button')).toHaveLength(0);
    expect(screen.getByRole('region', { name: 'Resolver' })).toHaveTextContent(/not run for this question/i);
  });

  it('shows the details bar for a chosen step and closes it', async () => {
    const onClose = vi.fn();
    const { rerender } = render(<PipelineFlow label="Ask" nodes={nodes} selected={1} onSelect={() => undefined} />);
    expect(screen.queryByRole('complementary', { name: /step details/i })).toBeNull();   // hidden while closed
    rerender(<PipelineFlow label="Ask" nodes={nodes} selected={1} onSelect={() => undefined} detail={{ title: 'Step 2 of 3', onClose, body: <p>What it did</p> }} />);
    const bar = screen.getByRole('complementary', { name: /step details/i });
    expect(within(bar).getByText('What it did')).toBeInTheDocument();
    await userEvent.click(within(bar).getByRole('button', { name: /close details/i }));
    expect(onClose).toHaveBeenCalled();
  });

  it('reports which step was chosen', async () => {
    const onSelect = vi.fn();
    render(<PipelineFlow label="Ask" nodes={nodes} selected={null} onSelect={onSelect} />);
    await userEvent.click(screen.getByRole('button', { name: /decide/i }));
    expect(onSelect).toHaveBeenCalledWith(2);
  });
});
