import {render, screen, waitFor} from '@testing-library/react';
import {MemoryRouter} from 'react-router-dom';
import {beforeEach, expect, it, vi} from 'vitest';
import {PartnerDetails} from './PartnerDetails';
const mocks = vi.hoisted(() => ({request:vi.fn(),raw:vi.fn(),kyc:vi.fn()}));
vi.mock('@/shared/api/client',async () => ({...await vi.importActual('@/shared/api/client'),apiRequest:mocks.request,apiRequestRaw:mocks.raw}));
vi.mock('../kycApi',() => ({getKyc:mocks.kyc}));
const partner = {id:'partner-1',partner_code:'P001',full_name:'Partner One',mobile:'9700000200',email:null,business_name:'Example business',approval_status:'active',kyc_status:'approved',approved_at:null,created_at:'2026-01-01',updated_at:'2026-01-01'};
beforeEach(() => {
  vi.clearAllMocks();
  mocks.request.mockImplementation((path:string) => Promise.resolve(path.includes('/metrics') ? {earned_minor:12345,paid_minor:2345,outstanding_minor:10000} : path.includes('/settings/') ? {submission_mode:'direct_to_afs'} : partner));
  mocks.raw.mockResolvedValue({data:[],meta:{pagination:{total:0}}});
  mocks.kyc.mockResolvedValue({status:'approved',answers:{address:'Test address'},documents:[]});
});
it('consolidates existing authorized profile, KYC, referral and financial responses',async () => {
  render(<MemoryRouter><PartnerDetails partner={partner} owner onClose={vi.fn()}/></MemoryRouter>);
  expect(await screen.findByText('Test address')).toBeVisible();
  expect(await screen.findByText('direct_to_afs')).toBeVisible();
  await waitFor(() => expect(mocks.request).toHaveBeenCalledWith('/referral-partners/portal/metrics?partner_id=partner-1'));
  expect(screen.getByText(/123.45/)).toBeVisible();
  expect(mocks.raw).toHaveBeenCalledWith(expect.stringContaining('financial-rules?partner_id=partner-1'));
  expect(mocks.raw).toHaveBeenCalledWith(expect.stringContaining('ledger?partner_id=partner-1'));
});
it('does not request Owner-only KYC, referral or finance data for a delegated list viewer',async () => {
  render(<MemoryRouter><PartnerDetails partner={partner} owner={false} onClose={vi.fn()}/></MemoryRouter>);
  await waitFor(() => expect(mocks.request).toHaveBeenCalledTimes(1));
  expect(mocks.request).toHaveBeenCalledWith('/referral-partners/partner-1');
  expect(mocks.kyc).not.toHaveBeenCalled();
  expect(mocks.raw).not.toHaveBeenCalled();
  expect(screen.queryByText('Commission summary and payment history')).not.toBeInTheDocument();
});
