export enum OrderStatus {
  RECEIVED = 'RECEIVED',
  PENDING_APPROVAL = 'PENDING_APPROVAL',
  APPROVED = 'APPROVED',
  REJECTED = 'REJECTED',
  SHIPPED = 'SHIPPED',
  CANCELLED = 'CANCELLED',
}

export interface OrderItem {
  productId: string;
  quantity: number;
  unitPrice: number;
}

export interface NewOrderInput {
  customerId: string;
  items: OrderItem[];
}

export interface OrderRecord {
  id: string;
  customerId: string;
  items: OrderItem[];
  totalAmount: number;
  status: OrderStatus;
  paymentId: string;
  paymentToken: string;
  shippingAddress: string;
}
