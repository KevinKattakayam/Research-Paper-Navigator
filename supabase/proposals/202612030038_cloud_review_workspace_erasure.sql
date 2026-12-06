-- Remove literature review headers with their owning workspace and Auth user.
begin;

alter table rpn_cloud.literature_reviews
    add constraint literature_reviews_workspace_fk
    foreign key (workspace_id) references rpn_cloud.workspaces(id) on delete cascade;

commit;
