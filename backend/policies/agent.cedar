permit(principal is Employee, action in [
    Action::"add_order", Action::"add_item", Action::"set_quantity", Action::"remove_item",
    Action::"check_stock", Action::"add_stock", Action::"create_inventory", Action::"low_stock", Action::"get_sales", Action::"export_report",
    Action::"credit_order", Action::"credit_bill", Action::"get_due", Action::"charge_credit", Action::"get_item_sales",
    Action::"get_price", Action::"current_bill"
], resource == Resource::"agent");
