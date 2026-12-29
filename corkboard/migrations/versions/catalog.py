from alembic import op

revision = "c001"
down_revision = None


def upgrade():
    for sql in """
 create table spaces(id text primary key,title text);
 create table boards(id text primary key,space text references spaces,title text,description text,creator text);
 create table people(id text primary key,name text unique,password text,board text references boards,active int default 1);
 create table sessions(hash text primary key,person text references people,csrf text,expires real);
 create table agents(id text primary key,name text,secret text,scope text,resource text,expires real);
 create table pins(id text primary key,title text,description text,note text,url text,source text,tags text,origin text,creator text,ref text,approved int default 0);
 create virtual table terms using fts5(id unindexed,body);
 create table membership(id text primary key,board text references boards,pin text references pins,unique(board,pin));
 create index bypin on membership(pin,board);
 create table stars(person text references people,pin text references pins,primary key(person,pin));
 create table proposals(id text primary key,member text,agent text,status text);
 create table audit(event text);
 create table receipts(kind text,actor text,operation text,key text,expires real,data text,primary key(kind,actor,operation,key));
 create table joinery_assets(ref text,variant text,resource text references pins,digest text,size integer,provenance text,primary key(ref,variant));
 create table joinery_jobs(id text primary key,kind text not null,payload text not null,principal text not null,credential text,resource text not null,status text not null,attempt integer not null default 0,due real not null,ticket text)
 """.split(";"):
        op.execute(sql)
