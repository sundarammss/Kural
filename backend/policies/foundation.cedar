// Every resource has a branch parent, except Shop itself.
forbid(principal, action, resource)
unless {
    context.active && context.registered && resource in context.shop &&
    (principal in Role::"OWNER" || resource in context.branch) &&
    (context.channel == "REST" || (context.channel == "VOICE" && context.verified))
};

permit(principal, action in [Action::"Self", Action::"Logout", Action::"StartShift",
    Action::"EndShift", Action::"StepUp"], resource)
when { principal == resource && context.channel == "REST" };

permit(principal, action == Action::"ManageVoice", resource)
when { principal == resource && context.channel == "REST" && context.stepped && context.confirmed };

permit(principal in Role::"OWNER", action in [Action::"ViewEmployees", Action::"ViewAudit",
    Action::"ShopSales"], resource);

permit(principal in Role::"OWNER", action in [Action::"CreateEmployee", Action::"ChangeEmployee",
    Action::"ManagePermissions", Action::"ManageSettings", Action::"ManageProducts",
    Action::"ManageRecipes", Action::"ApproveCancellation"], resource)
when { context.confirmed && context.channel == "REST" };

permit(principal in Role::"OWNER", action == Action::"ExportReport", resource)
when { context.confirmed && context.stepped && context.channel == "REST" };

permit(principal, action == Action::"Transcribe", resource)
when { principal == resource && context.shifted && context.channel == "VOICE" && context.verified };
