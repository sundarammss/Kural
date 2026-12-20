permit(principal == Employee::"probe", action == Action::"quote", resource == Resource::"agent")
when { context.input.quantity > 0 && context.input.quantity <= 5 };
