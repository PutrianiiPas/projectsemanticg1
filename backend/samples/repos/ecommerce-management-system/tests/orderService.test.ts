import { OrderService, HIGH_VALUE_ORDER_THRESHOLD } from '../src/services/orderService';
import { ApprovalStatus } from '../src/types/workflow';

describe('OrderService.evaluateOrderApproval', () => {
  it('requires senior review for orders at the high-value threshold', async () => {
    const repo: any = {
      findById: jest.fn().mockResolvedValue({ id: 'o-1', totalAmount: HIGH_VALUE_ORDER_THRESHOLD }),
      updateStatus: jest.fn(),
    };
    const service = new OrderService(repo, {} as any, {} as any, {} as any, { triggerWorkflowEvent: jest.fn() } as any);
    const result = await service.evaluateOrderApproval('o-1', 10000);
    expect(result.status).toBe(ApprovalStatus.PENDING_SENIOR_REVIEW);
  });
});
