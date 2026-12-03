export enum ApprovalStatus {
  APPROVED = 'APPROVED',
  PENDING_SENIOR_REVIEW = 'PENDING_SENIOR_REVIEW',
  REJECTED = 'REJECTED',
}

export interface ApprovalResult {
  status: ApprovalStatus;
  threshold?: number;
  approverId?: string;
  timestamp?: number;
}
