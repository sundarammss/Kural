permit(principal is Employee, action in [
    Action::"add_order", Action::"add_item", Action::"set_quantity", Action::"remove_item",
    Action::"check_stock", Action::"get_sales", Action::"export_report",
    Action::"get_price", Action::"current_bill"
], resource == Resource::"agent");
