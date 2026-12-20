forbid(principal, action in [Action::"ViewProducts", Action::"ViewStock", Action::"CreateDraft",
    Action::"ModifyDraft", Action::"ConfirmBill", Action::"Discount", Action::"ShiftSales",
    Action::"ManageInventory", Action::"RecordPurchase", Action::"BranchSales",
    Action::"CancelBill", Action::"Refund"], resource)
unless { context.shifted || principal in Role::"OWNER" };

permit(principal, action in [Action::"ViewProducts", Action::"ViewStock", Action::"CreateDraft"], resource);

permit(principal, action == Action::"ShiftSales", resource)
when { context.ownShift };

permit(principal, action in [Action::"ModifyDraft", Action::"Discount", Action::"ConfirmBill"], resource)
when {
    context.ownShift && context.draft &&
    context.discount >= 0 &&
    (context.discount <= 500 || (!(principal in Role::"CASHIER") && context.discount <= 1500)) &&
    (action != Action::"ConfirmBill" || (context.confirmed && context.channel == "REST"))
};

permit(principal, action == Action::"BranchSales", resource)
when { principal in Role::"MANAGER" || principal in Role::"OWNER" };

permit(principal, action in [Action::"ManageInventory", Action::"RecordPurchase",
    Action::"CancelBill", Action::"Refund"], resource)
when {
    (principal in Role::"MANAGER" || principal in Role::"OWNER") &&
    context.channel == "REST" && context.confirmed &&
    (action != Action::"CancelBill" || (context.completed && context.approved)) &&
    (action != Action::"Refund" || (context.completed && context.stepped &&
        context.amount > 0 && context.amount <= 500000))
};

forbid(principal, action == Action::"CreateDraft", resource)
when { context.discount != 0 };

forbid(principal, action == Action::"ApproveCancellation", resource)
unless { context.completed };

permit(principal, action in [Action::"ViewCredit", Action::"RecordCredit"], resource)
when {
    context.shifted && (principal in Role::"OWNER" || principal in Role::"MANAGER") &&
    (action == Action::"ViewCredit" || (context.channel == "REST" && context.confirmed))
};

permit(principal, action == Action::"PrepareInventory", resource)
when { context.shifted && (principal in Role::"MANAGER" || principal in Role::"OWNER") };
