import { MemoryRouter } from 'react-router-dom';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { Answer, Source } from '@/api/types';
import { AnswerCard } from './AnswerCard';

const source = (over: Partial<Source>): Source => ({
  chunk_id: 'c1', doc_uid: 'D-1', doc_id: 'AC-POL-1', title: 'Leave Policy', doc_type: 'POLICY', clause_no: '6.1', text: 'Notice period is 30 calendar days.',
  value: '30 calendar days', authority: 1, effective_date: '2020-08-01', expiry_date: null, doc_status: 'APPROVED', why: 'applies', used: true, label: 'S1', ...over,
});

const answer = (over: Partial<Answer>): Answer => ({
  id: 'Q-1', text: 'How much notice?', region: null, as_of: '2025-06-30', status: 'CONFLICT_RESOLVED', final_value: '30 calendar days',
  answer: '30 calendar days [S1]. The later version applies.', rule_applied: 'effective_date', reason: 'The later version applies.', resolution_steps: ['date: older version dropped'],
  sources: [source({}), source({ chunk_id: 'c2', doc_id: 'AC-POL-2', value: '60 calendar days', used: false, label: null, why: 'older version', effective_date: '2019-07-02' })],
  clarification: null, passport_hash: 'a'.repeat(64), trust_version: 1, timings_ms: { retrieval: 1, resolve: 1, critic: null },
  asked_at: '2025-06-30T10:00:00Z', asked_by: 'demo-end_user', escalation: null, ...over,
});

const renderCard = (a: Answer, props = {}) => render(<MemoryRouter><AnswerCard answer={a} {...props} /></MemoryRouter>);

describe('AnswerCard', () => {
  it('leads with the value, names the status, and shows the source that applies', () => {
    renderCard(answer({}));
    expect(screen.getByText('Conflict resolved')).toBeInTheDocument();
    expect(screen.getAllByText('30 calendar days').length).toBeGreaterThan(0);
    expect(screen.getAllByText('AC-POL-1').length).toBeGreaterThan(0);     // in the citation and in the comparison table
    expect(screen.queryByText(/\[S1\]/)).not.toBeInTheDocument();      // label markers are for the code, not the reader
  });

  it('does not show a value for an unresolved answer', () => {
    renderCard(answer({ status: 'UNRESOLVED', final_value: null, answer: 'The sources conflict.', reason: 'Same date.', sources: [source({ used: false })] }));
    expect(screen.getByText('Unresolved')).toBeInTheDocument();
    expect(screen.getByText(/rules cannot choose/i)).toBeInTheDocument();
  });

  it('offers the choices when the question needs clarifying', async () => {
    const onClarify = vi.fn();
    renderCard(answer({ status: 'NEEDS_CLARIFICATION', final_value: null, sources: [], clarification: { field: 'region', options: ['UK', 'US'] } }), { onClarify });
    await userEvent.click(screen.getByRole('button', { name: 'US' }));
    expect(onClarify).toHaveBeenCalledWith({ field: 'region', value: 'US' });
  });

  it('sends the reason when the person escalates, and keeps the button disabled until there is one', async () => {
    const onEscalate = vi.fn().mockResolvedValue(undefined);
    renderCard(answer({}), { onEscalate });
    await userEvent.click(screen.getByRole('button', { name: /escalate to a person/i }));
    const send = screen.getByRole('button', { name: /send to a knowledge admin/i });
    expect(send).toBeDisabled();
    await userEvent.type(screen.getByLabelText(/what looks wrong/i), 'Different number last week');
    await userEvent.click(send);
    expect(onEscalate).toHaveBeenCalledWith('Different number last week');
  });
});

describe('AnswerCard verification', () => {
  const claim = (over = {}) => ({ id: 'C1', kind: 'fact' as const, role: 'applies', text: 'The notice is 30 calendar days.', cites: ['S1'], verdict: 'SUPPORTED' as const, reasons: [], in_force: true,
    entailed_by: [{ chunk_id: 'c1', doc_id: 'AC-POL-1', doc_type: 'POLICY', clause_no: '6.1', authority: 1, effective_date: '2020-08-01', text: 't', via: 'cited', entailment: 0.99, contradiction: 0, in_force: true, why: 'applies', label: 'S1' }],
    contradicted_by: [], ...over });

  it('says a verified answer was checked with NLI and shows what entailed each claim', () => {
    renderCard(answer({ outcome: 'verified', writer: 'rule-based drafter', claims: [claim()], checks: { nli_model: 'nli-test', nli_pairs: 4, critic_seconds: 0.5 } }));
    expect(screen.getByText('Verified')).toBeInTheDocument();
    expect(screen.getByText(/Entailed by AC-POL-1 clause 6.1 \(99%\)/)).toBeInTheDocument();
  });

  it('does not show a value when the draft could not be written or verified', () => {
    renderCard(answer({ outcome: 'unavailable', sources: [], error: 'Gemma is not configured: set the GEMINI_API_KEY environment variable.', answer: 'The answer could not be written. Gemma is not configured.' }));
    expect(screen.getByText('The answer could not be written')).toBeInTheDocument();
    expect(screen.queryByText('30 calendar days')).not.toBeInTheDocument();
  });

  it('lets the person choose the staff group when the question did not name one', async () => {
    const onClarify = vi.fn();
    renderCard(answer({ status: 'NEEDS_CLARIFICATION', final_value: null, sources: [], clarification: { field: 'subject', options: ['Data staff at Headquarters', 'HR staff at Headquarters'] } }), { onClarify });
    await userEvent.selectOptions(screen.getByLabelText('Staff group or product'), 'HR staff at Headquarters');
    await userEvent.click(screen.getByRole('button', { name: 'Ask again' }));
    expect(onClarify).toHaveBeenCalledWith({ field: 'subject', value: 'HR staff at Headquarters' });
  });
  it('asks for a missing fact and sends what the person types', async () => {
    const onClarify = vi.fn();
    renderCard(answer({ status: 'NEEDS_CLARIFICATION', final_value: null, sources: [], clarification: { field: 'facts', options: [], attribute: 'hire date', prompt: 'What is your hire date?' } }), { onClarify });
    expect(screen.getByText('What is your hire date?')).toBeInTheDocument();
    const ask = screen.getByRole('button', { name: 'Ask again' });
    expect(ask).toBeDisabled();
    await userEvent.type(screen.getByLabelText('hire date'), 'I was hired in March 2025.');
    await userEvent.click(ask);
    expect(onClarify).toHaveBeenCalledWith({ field: 'facts', value: 'I was hired in March 2025.' });
  });
});
